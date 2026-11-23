"""Is retrieval the ceiling? Extraction over the retrieved chunks vs over the whole pliego, cached.

    uv run python scripts/count_full_context.py      # once, free: tokens per tender
    uv run python scripts/full_context_eval.py       # dry run: the plan and the expected cost
    uv run python scripts/full_context_eval.py --run

Two arms on the same tenders, same model, prompt and scoring (licita.coach.measure):
- rag:  the chunks the saved analyses retrieved (as `licita coach` and the model comparison);
- full: every chunk of every document, no overlap, in the cached prefix; the five field groups
  read the same prefix, the first one writes the cache.
Only tenders whose whole text stays under MAX_TOKENS run: Claude Haiku 5.5 bills 5x per token
past 100K prompt tokens, and the tool schema and field list add ~2K on top of the count.

The gap between the arms is the share of extraction errors that retrieval causes; what the full
arm still gets wrong is reading (prompt, schema, model) or labels.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from licita import budget
from licita.coach.measure import FrozenTender, Measurement, load_frozen, measure
from licita.config import load_config
from licita.documents.chunk import Chunk, chunk_pages
from licita.documents.pdf import read_pdf
from licita.documents.source import local_documents
from licita.env import load_env
from licita.evals.labels import Label, load_labels
from licita.extract.fields import GROUPS
from licita.llm.factory import LazyLLM
from licita.llm.metered import Call, Metered
from licita.retrieval.hybrid import Hit

TOKENS = Path("runs/full_context_tokens.json")
MAX_TOKENS = 96_000
PROMPT = Path("prompts/extraction.md")
OUTPUT_PER_CALL = 1100  # p50 of the saved extraction calls (thinking included), with margin
RAG_INPUT_PER_CALL = 6000


def full_tender(cfg: Any, label: Label) -> FrozenTender:
    chunks: list[Chunk] = []
    for pdf in local_documents(cfg.analysis.pliegos_dir, label.entry_id):
        chunks += chunk_pages(pdf.stem, read_pdf(pdf), cfg.analysis.chunk_max_chars, 0)
    hits = [Hit(c, 0.0, None, 0) for c in chunks]
    return FrozenTender(label, {g.name: hits for g in GROUPS}, {c.id: c for c in chunks})


def expected_usd(tokens: dict[str, int], repeats: int, p_in: Decimal, p_out: Decimal) -> Decimal:
    groups = len(GROUPS)
    out = Decimal(OUTPUT_PER_CALL * groups) * p_out
    full = sum(
        (Decimal(t) * (Decimal("1.25") + Decimal("0.1") * (groups - 1)) * p_in + out)
        for t in tokens.values()
    )
    rag = len(tokens) * (Decimal(RAG_INPUT_PER_CALL * groups) * p_in + out)
    return (full + rag) * repeats / 1_000_000


def report(name: str, m: Measurement, calls: list[Call], n: int, repeats: int) -> dict[str, Any]:
    usd = sum((c.usd for c in calls), Decimal(0))
    return {
        "arm": name,
        "accuracy": m.accuracy,
        "noise": m.noise,
        "fields": m.field_accuracy(),
        "per_tender": m.tender_accuracy(),
        "usd": str(usd),
        "usd_per_tender": str(usd / (n * repeats)) if n else "0",
        "cache_read_tokens": sum(c.cache_read_tokens for c in calls),
        "cache_write_tokens": sum(c.cache_write_tokens for c in calls),
        "cut": sum(1 for c in calls if c.stop == "max_tokens"),
    }


async def run(cfg: Any, labels: list[Label], repeats: int) -> list[dict[str, Any]]:
    prompt = PROMPT.read_text("utf-8")
    choice = cfg.llm["extraction"]
    rag, skipped = load_frozen(cfg, labels)
    if skipped:
        print(f"no replayable analysis (left out of both arms): {skipped}")
    keep = {t.number for t in rag}
    full = [full_tender(cfg, lb) for lb in labels if lb.number in keep]
    rows = []
    for name, tenders, cache in (("rag", rag, False), ("full", full, True)):
        calls: list[Call] = []
        llm = Metered(
            LazyLLM(choice), "extraction", choice.usd_per_mtok_in, choice.usd_per_mtok_out, calls
        )
        try:
            by_split = {}
            for split in ("dev", "heldout"):
                part = [t for t in tenders if t.split == split]
                if part:
                    by_split[split] = await measure(
                        llm, prompt, part, repeats, choice.structured_output, 4096, cache
                    )
        finally:
            await llm.aclose()
        budget.record(calls, run_id=f"full-context-{name}")
        for split, m in by_split.items():
            n = len([t for t in tenders if t.split == split])
            rows.append({"split": split, **report(name, m, [], n, repeats)})
        rows.append(
            {"split": "all", **report(name, _merge(by_split), calls, len(tenders), repeats)}
        )
    return rows


def _merge(parts: dict[str, Measurement]) -> Measurement:
    per_tender: dict[str, dict[str, float]] = {}
    for m in parts.values():
        per_tender |= m.per_tender
    noise = [a for m in parts.values() for a in m.repeat_accuracy]
    return Measurement(per_tender, noise[:1])


def print_table(rows: list[dict[str, Any]]) -> None:
    print(f"\n{'arm':5} {'split':8} {'accuracy':>9}  $/tender  cache read/write")
    for r in rows:
        cache = (
            f"{r['cache_read_tokens']:,}/{r['cache_write_tokens']:,}" if r["split"] == "all" else ""
        )
        cost = f"{Decimal(r['usd_per_tender']):.4f}" if r["split"] == "all" else ""
        print(f"{r['arm']:5} {r['split']:8} {r['accuracy']:9.1%}  {cost:>8}  {cache}")
    fields = sorted({f for r in rows for f in r["fields"]})
    by = {(r["arm"], r["split"]): r for r in rows}
    print(f"\n{'field (all splits)':24} {'rag':>6} {'full':>6}")
    for f in fields:
        a, b = by[("rag", "all")]["fields"].get(f), by[("full", "all")]["fields"].get(f)
        print(f"{f:24} {a or 0:6.0%} {b or 0:6.0%}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    load_env()
    cfg = load_config()
    if not TOKENS.exists():
        raise SystemExit(f"{TOKENS} missing: run scripts/count_full_context.py first (free)")
    tokens: dict[str, int] = json.loads(TOKENS.read_text("utf-8"))
    fits = {n: t for n, t in tokens.items() if t <= MAX_TOKENS}
    labels = [lb for lb in load_labels() if lb.number in fits]
    choice = cfg.llm["extraction"]
    print(f"model {choice.model}; {len(labels)} tenders under {MAX_TOKENS:,} tokens:")
    for lb in labels:
        print(f"  {lb.number} {lb.split:8} {fits[lb.number]:7,}")
    cost = expected_usd(
        {lb.number: fits[lb.number] for lb in labels},
        a.repeats,
        choice.usd_per_mtok_in,
        choice.usd_per_mtok_out,
    )
    print(f"{a.repeats} repeats, both arms: expected ~${cost:.2f}")
    print(budget.check(cost))
    if not a.run:
        print("dry run: nothing called. --run to run it.")
        return
    rows = asyncio.run(run(cfg, labels, a.repeats))
    print_table(rows)
    out = Path("runs/compare") / f"full-context-{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    out.write_text(json.dumps(rows, indent=1, ensure_ascii=False), "utf-8")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
