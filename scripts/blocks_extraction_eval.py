"""Does reading parent blocks extract better than reading chunks? (small-to-big, 23 Nov)

    uv run python scripts/blocks_extraction_eval.py          # dry run: plan and expected cost
    uv run python scripts/blocks_extraction_eval.py --run

Retrieval recall alone cannot say: it checks that the labelled sentence reaches the extraction,
not that its context does (a table's header, the condition above an amount, the "o bien" below
it). So both arms extract, with the same model, prompt and scoring (licita.coach.measure):
- chunks: BM25 + voyage-4 -> 20 candidates -> rerank-2.5 -> 6 chunks per search (the graph now);
- blocks: the same search over chunks, lifted to parent blocks of <= 2,000 tokens, reranked,
  3 blocks per search (the fewest that match the chunks' recall: 94% dev / 96% heldout).
Embeddings and rankings come from the local caches (data/embeddings.db, data/rerank.db).
Tenders whose analysis stopped before extraction (a feed rule) are left out, as in the eval.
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
from licita.coach.measure import FrozenTender, Measurement, measure
from licita.config import load_config
from licita.documents.blocks import CHARS_PER_TOKEN, parent_blocks, parent_of
from licita.documents.chunk import Chunk, chunk_pages
from licita.documents.pdf import read_pdf
from licita.documents.source import local_documents
from licita.env import load_env
from licita.evals.labels import Label, load_labels
from licita.extract.fields import GROUPS
from licita.graph import group_hits
from licita.llm.factory import LazyLLM, build_embedder, build_reranker
from licita.llm.metered import Call, Metered
from licita.retrieval.hybrid import HybridIndex

PROMPT = Path("prompts/extraction.md")
BLOCK_TOKENS, BLOCK_KEEP, CHUNK_KEEP, CANDIDATES = 2000, 3, 6, 20
ANALYSES = Path("runs/analyses")


async def frozen_arms(
    cfg: Any, labels: list[Label]
) -> tuple[list[FrozenTender], list[FrozenTender]]:
    retrieval_calls: list[Call] = []
    embedder = build_embedder(cfg.llm["embeddings"], retrieval_calls)
    reranker = build_reranker(cfg.llm["rerank"], retrieval_calls)
    chunks_arm, blocks_arm = [], []
    try:
        for lb in labels:
            small: list[Chunk] = []
            blocks: list[Chunk] = []
            parents: dict[str, Chunk] = {}
            for pdf in local_documents(cfg.analysis.pliegos_dir, lb.entry_id):
                pages = read_pdf(pdf)
                cs = chunk_pages(pdf.stem, pages, cfg.analysis.chunk_max_chars)
                bs = parent_blocks(pdf.stem, pages, BLOCK_TOKENS * CHARS_PER_TOKEN)
                small += cs
                blocks += bs
                parents |= parent_of(cs, bs)
            index = await HybridIndex.build(small, embedder)
            known = {c.id: c for c in small + blocks}
            k = cfg.analysis.top_k
            h_chunks = {
                g.name: await group_hits(index, g, k, reranker, CANDIDATES, CHUNK_KEEP)
                for g in GROUPS
            }
            h_blocks = {
                g.name: await group_hits(index, g, k, reranker, CANDIDATES, BLOCK_KEEP, parents)
                for g in GROUPS
            }
            chunks_arm.append(FrozenTender(lb, h_chunks, known))
            blocks_arm.append(FrozenTender(lb, h_blocks, known))
    finally:
        budget.record(retrieval_calls, run_id="blocks-eval-retrieval")
        for c in (embedder, reranker):
            close = getattr(c, "aclose", None)
            if close:
                await close()
    return chunks_arm, blocks_arm


def tokens_read(tenders: list[FrozenTender]) -> float:
    total = sum(len(h.chunk.text) for t in tenders for hs in t.hits.values() for h in hs)
    return total / CHARS_PER_TOKEN / max(len(tenders), 1)


async def run(cfg: Any, labels: list[Label], repeats: int) -> list[dict[str, Any]]:
    prompt = PROMPT.read_text("utf-8")
    choice = cfg.llm["extraction"]
    chunks_arm, blocks_arm = await frozen_arms(cfg, labels)
    rows = []
    for name, tenders in (("chunks", chunks_arm), ("blocks", blocks_arm)):
        calls: list[Call] = []
        llm = Metered(
            LazyLLM(choice), "extraction", choice.usd_per_mtok_in, choice.usd_per_mtok_out, calls
        )
        per: dict[str, Measurement] = {}
        try:
            for split in ("dev", "heldout"):
                part = [t for t in tenders if t.split == split]
                per[split] = await measure(llm, prompt, part, repeats, choice.structured_output)
        finally:
            await llm.aclose()
        usd = budget.record(calls, run_id=f"blocks-eval-{name}")
        for split, m in per.items():
            rows.append(
                {
                    "arm": name,
                    "split": split,
                    "accuracy": m.accuracy,
                    "noise": m.noise,
                    "fields": m.field_accuracy(),
                }
            )
        rows.append(
            {
                "arm": name,
                "split": "cost",
                "usd_per_tender": float(usd) / (len(tenders) * repeats),
                "tokens_read": tokens_read(tenders),
                "cut": sum(1 for c in calls if c.stop == "max_tokens"),
            }
        )
    return rows


def print_table(rows: list[dict[str, Any]]) -> None:
    by = {(r["arm"], r["split"]): r for r in rows}
    print(f"\n{'arm':7} {'dev':>7} {'heldout':>8} {'noise':>6}  tokens read  $/tender  cut")
    for arm in ("chunks", "blocks"):
        d, h, c = by[(arm, "dev")], by[(arm, "heldout")], by[(arm, "cost")]
        print(
            f"{arm:7} {d['accuracy']:7.1%} {h['accuracy']:8.1%} {max(d['noise'], h['noise']):6.3f}"
            f"  {c['tokens_read']:11,.0f}  {c['usd_per_tender']:8.4f}  {c['cut']}"
        )
    fields = sorted(by[("chunks", "dev")]["fields"])
    print(
        f"\n{'field':22} {'chunks dev':>10} {'blocks dev':>10} "
        f"{'chunks held':>11} {'blocks held':>11}"
    )
    for f in fields:
        vals = [
            by[(a, s)]["fields"].get(f, 0) for s in ("dev", "heldout") for a in ("chunks", "blocks")
        ]
        print(f"{f:22} {vals[0]:10.0%} {vals[1]:10.0%} {vals[2]:11.0%} {vals[3]:11.0%}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    load_env()
    cfg = load_config()
    labels = []
    for lb in load_labels():
        path = ANALYSES / f"{lb.number}.json"
        if path.exists() and json.loads(path.read_text("utf-8")).get("fields"):
            labels.append(lb)
    choice = cfg.llm["extraction"]
    calls_per_arm = len(labels) * len(GROUPS) * a.repeats
    # chunks ~13K tokens per tender, blocks ~36K (scripts/retrieval_eval.py --blocks); output
    # ~1,100 tokens per call, thinking included
    in_tokens = (13_000 + 36_000) * len(labels) * a.repeats
    out_tokens = 2 * calls_per_arm * 1100
    cost = (
        Decimal(in_tokens) * choice.usd_per_mtok_in + Decimal(out_tokens) * choice.usd_per_mtok_out
    ) / 1_000_000
    print(
        f"{len(labels)} tenders, {a.repeats} repeats, 2 arms, "
        f"{2 * calls_per_arm} calls ({choice.model})"
    )
    print(f"expected ~${cost:.2f}")
    print(budget.check(cost))
    if not a.run:
        print("dry run: nothing called. --run to run it.")
        return
    rows = asyncio.run(run(cfg, labels, a.repeats))
    print_table(rows)
    out = Path("runs/compare") / f"blocks-extraction-{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    out.write_text(json.dumps(rows, indent=1, ensure_ascii=False), "utf-8")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
