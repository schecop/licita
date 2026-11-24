"""How the extraction call is put: explicit status, XML fragments, and how much Haiku thinks (E15).

    uv run python scripts/reading_eval.py          # dry run: plan and expected cost
    uv run python scripts/reading_eval.py --run

Retrieval is frozen: every arm reads the chunks the saved analyses retrieved (runs/analyses/,
licita.coach.measure.load_frozen), so a change in the score is the reading's doing. Same model,
schema limits and scoring (`licita eval`'s value rule) in every arm; each tender `--repeats`
times, because the same call does not give the same answer twice.
- base: prompts/extraction_plain.md, nulls carry the meaning (the pipeline as of E14);
- status_xml: prompts/extraction.md (in production since E15), a status per field before its
  citation and value, the fragments as <fragmento> inside <pliego>;
- status_xml_low: the same with `output_config.effort: low` (Haiku 5.5 thinks at `medium` by
  default; its thinking is billed as output and cut 6 calls in E13).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from licita import budget
from licita.coach.measure import FrozenTender, load_frozen, measure
from licita.config import ModelChoice, load_config
from licita.env import load_env
from licita.evals.labels import load_labels
from licita.extract.extractor import PLAIN, ReadingStyle
from licita.extract.fields import GROUPS
from licita.llm.factory import LazyLLM
from licita.llm.metered import Call, Metered

PROMPTS = Path("prompts")
ARMS: dict[str, tuple[str, ReadingStyle, dict[str, Any]]] = {
    "base": ("extraction_plain.md", PLAIN, {}),
    "status_xml": ("extraction.md", ReadingStyle(status=True, xml=True), {}),
    "status_xml_low": (
        "extraction.md",
        ReadingStyle(status=True, xml=True),
        {"output_config": {"effort": "low"}},
    ),
}
# per tender, from the 20 analyses of E14: ~5 extraction calls, ~$0.0075 (thinking included)
USD_PER_TENDER = Decimal("0.0075")


def _choice(base: ModelChoice, extra: dict[str, Any]) -> ModelChoice:
    return base.model_copy(update={"options": {**base.options, **extra}})


async def run_arm(
    cfg: Any, name: str, tenders: list[FrozenTender], repeats: int
) -> list[dict[str, Any]]:
    prompt_file, style, extra = ARMS[name]
    prompt = (PROMPTS / prompt_file).read_text("utf-8")
    choice = _choice(cfg.llm["extraction"], extra)
    calls: list[Call] = []
    llm = Metered(
        LazyLLM(choice), "extraction", choice.usd_per_mtok_in, choice.usd_per_mtok_out, calls
    )
    rows = []
    try:
        for split in ("dev", "heldout"):
            part = [t for t in tenders if t.split == split]
            m = await measure(
                llm,
                prompt,
                part,
                repeats,
                choice.structured_output,
                cfg.analysis.extraction_max_tokens,
                style=style,
            )
            rows.append(
                {
                    "arm": name,
                    "split": split,
                    "accuracy": m.accuracy,
                    "repeats": m.repeat_accuracy,
                    "noise": m.noise,
                    "fields": m.field_accuracy(),
                    "misses": [
                        {"tender": x.tender, "field": x.field, "check": x.check} for x in m.misses
                    ],
                }
            )
    finally:
        await llm.aclose()
    usd = budget.record(calls, run_id=f"reading-eval-{name}")
    out = sorted(c.output_tokens for c in calls)
    lat = sorted(c.latency_ms for c in calls)
    rows.append(
        {
            "arm": name,
            "split": "cost",
            "usd_per_tender": float(usd) / (len(tenders) * repeats),
            "output_tokens_p50": statistics.median(out) if out else 0,
            "output_tokens_max": out[-1] if out else 0,
            "latency_p50_ms": statistics.median(lat) if lat else 0,
            "latency_p95_ms": lat[int(0.95 * (len(lat) - 1))] if lat else 0,
            "stops": {s: sum(c.stop == s for c in calls) for s in {c.stop for c in calls}},
        }
    )
    return rows


def print_table(rows: list[dict[str, Any]], arms: list[str]) -> None:
    by = {(r["arm"], r["split"]): r for r in rows}
    print(
        f"\n{'arm':15} {'dev':>6} {'held':>6} {'noise':>6} {'$/tender':>9} "
        f"{'out p50':>8} {'out max':>8} {'lat p50':>8} {'lat p95':>8}  stops"
    )
    for a in arms:
        d, h, c = by[(a, "dev")], by[(a, "heldout")], by[(a, "cost")]
        print(
            f"{a:15} {d['accuracy']:6.1%} {h['accuracy']:6.1%} "
            f"{max(d['noise'], h['noise']):6.3f} {c['usd_per_tender']:9.4f} "
            f"{c['output_tokens_p50']:8.0f} {c['output_tokens_max']:8.0f} "
            f"{c['latency_p50_ms'] / 1000:7.1f}s {c['latency_p95_ms'] / 1000:7.1f}s  {c['stops']}"
        )
    fields = sorted(by[(arms[0], "dev")]["fields"])
    head = " ".join(f"{a[:13] + ' ' + s[:4]:>18}" for s in ("dev", "heldout") for a in arms)
    print(f"\n{'field':22} {head}")
    for f in fields:
        vals = " ".join(
            f"{by[(a, s)]['fields'].get(f, 0):18.0%}" for s in ("dev", "heldout") for a in arms
        )
        print(f"{f:22} {vals}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--arms", nargs="+", default=list(ARMS), choices=list(ARMS))
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    load_env()
    cfg = load_config()
    tenders, skipped = load_frozen(cfg, load_labels())
    tenders = [t for t in tenders if t.hits]
    cost = USD_PER_TENDER * len(tenders) * a.repeats * len(a.arms)
    print(
        f"{len(tenders)} tenders (skipped {skipped}), {a.repeats} repeats, arms {a.arms}: "
        f"{len(tenders) * len(GROUPS) * a.repeats * len(a.arms)} calls "
        f"({cfg.llm['extraction'].model})"
    )
    print(f"expected ~${cost:.2f} (effort low should cost less: less thinking)")
    print(budget.check(cost))
    if not a.run:
        print("dry run: nothing called. --run to run it.")
        return

    async def all_arms() -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for name in a.arms:
            rows += await run_arm(cfg, name, tenders, a.repeats)
        return rows

    rows = asyncio.run(all_arms())
    print_table(rows, a.arms)
    out = Path("runs/compare") / f"reading-{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    out.write_text(json.dumps(rows, indent=1, ensure_ascii=False), "utf-8")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
