"""Retrieval recall per field against the labels, per embedder and reranker. No LLM calls.

    uv run python scripts/retrieval_eval.py [--split dev|heldout|all]
        [--embedders hashing,openai,voyage-4,voyage-4-large] [--rerank rerank-2.5,rerank-3] [--run]

For each labelled field with a place (doc, page, quote), a variant "retrieves" it when a chunk on
that page holding the quote is among the chunks the variant would show the extraction for the
field's group. Every variant runs the graph's own searches (licita.graph.group_hits: the group
query plus the per-field searches in FieldGroup.extra); a reranked variant takes N_CANDIDATES
per search and keeps the same number the graph keeps, so it shows as many chunks as the graph.
Choose a variant on dev, check it on heldout.

Without --run only the free hashing embedder runs, and the cost of the rest is printed. Paid
vectors and rankings are cached (data/embeddings.db, data/rerank.db): a second run is free.

History (22 Nov): with BM25 + hashing and per-field searches, 83% dev / 82% heldout; OpenAI
text-embedding-3-small did not beat it (88% dev, 76% heldout); two natural-sentence searches for
solvency raised it to 88% / 86% with either embedder (now in FieldGroup.extra).
"""

from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable
from decimal import Decimal

from licita import budget
from licita.config import ModelChoice, load_config
from licita.documents.blocks import CHARS_PER_TOKEN, parent_blocks, parent_of
from licita.documents.chunk import Chunk
from licita.documents.pdf import read_pdf
from licita.documents.source import local_documents
from licita.env import load_env
from licita.evals.labels import Where, load_labels
from licita.evals.run import _chunks
from licita.extract.citations import quote_in
from licita.extract.fields import GROUPS, FieldGroup
from licita.graph import group_hits
from licita.llm.factory import build_embedder, build_reranker
from licita.llm.metered import Call
from licita.retrieval.embed import APIEmbedder, Embedder, HashingEmbedder
from licita.retrieval.hybrid import HybridIndex
from licita.retrieval.rerank import Reranker, VoyageReranker

GROUP_OF = {f.name: g.name for g in GROUPS for f in g.fields}
K = 8  # the graph's top_k for the group query (config analysis.top_k)
N_CANDIDATES = 20  # per search, for the reranker to choose from
BLOCK_TOKENS = 2000  # parent block cap for --blocks (Pablo, 23 Nov)

# list prices for the cost line; Voyage's first 200M tokens per account are free (docs, 22 Nov)
EMBEDDERS = {
    "openai": ModelChoice(
        provider="openai",
        model="text-embedding-3-small",
        usd_per_mtok_in=Decimal("0.02"),
        usd_per_mtok_out=Decimal(0),
    ),
    "voyage-4": ModelChoice(
        provider="voyage", model="voyage-4", usd_per_mtok_in=Decimal(0), usd_per_mtok_out=Decimal(0)
    ),
    "voyage-4-large": ModelChoice(
        provider="voyage",
        model="voyage-4-large",
        usd_per_mtok_in=Decimal(0),
        usd_per_mtok_out=Decimal(0),
    ),
}
RERANKERS = {
    name: ModelChoice(
        provider="voyage", model=name, usd_per_mtok_in=Decimal(0), usd_per_mtok_out=Decimal(0)
    )
    for name in ("rerank-2.5", "rerank-2.5-lite", "rerank-3")
}

Variant = Callable[[HybridIndex, FieldGroup], Awaitable[set[str]]]


def graph_variant(lexical_on: bool = True) -> Variant:
    """The graph's searches; with `lexical_on=False`, ranked by the embedding alone."""

    async def run(index: HybridIndex, g: FieldGroup) -> set[str]:
        if lexical_on:
            return {h.chunk.id for h in await group_hits(index, g, K)}
        ids: set[str] = set()
        for query, k in [(g.query, K), *g.extra]:
            ids |= {h.chunk.id for h in await index.search(query, k, lexical_on=False)}
        return ids

    return run


def ceiling_variant(n: int) -> Variant:
    """Every search's top n by the hybrid search alone: the most a reranker over n can find."""

    async def run(index: HybridIndex, g: FieldGroup) -> set[str]:
        ids: set[str] = set()
        for query, _ in [(g.query, K), *g.extra]:
            ids |= {h.chunk.id for h in await index.search(query, n)}
        return ids

    return run


def rerank_variant(reranker: Reranker, lexical_on: bool = True, keep: int = 6) -> Variant:
    """The graph's searches with the reranker (licita.graph.group_hits): N_CANDIDATES hybrid
    candidates per search, ordered by the group's rerank instructions, `keep` kept."""

    async def run(index: HybridIndex, g: FieldGroup) -> set[str]:
        if lexical_on:
            hits = await group_hits(index, g, K, reranker, N_CANDIDATES, keep)
            return {h.chunk.id for h in hits}
        ids: set[str] = set()
        for query, _, instruction in g.searches():
            pool = await index.search(query, N_CANDIDATES, lexical_on=False)
            order = await reranker.rerank(instruction, [h.chunk.indexed for h in pool])
            ids |= {pool[i].chunk.id for i in order[:keep]}
        return ids

    return run


# small-to-big: the current tender's chunk id -> parent block, set per tender in main
PARENTS: dict[str, Chunk] = {}


def blocks_variant(reranker: Reranker, keep: int) -> Variant:
    """Small-to-big through the graph: search chunks, lift to parent blocks, rerank blocks."""

    async def run(index: HybridIndex, g: FieldGroup) -> set[str]:
        hits = await group_hits(index, g, K, reranker, N_CANDIDATES, keep, PARENTS)
        return {h.chunk.id for h in hits}

    return run


async def main(
    split: str | None,
    embedder_names: list[str],
    rerank_names: list[str],
    run: bool,
    sweep: bool = False,
    blocks: bool = False,
) -> None:
    load_env()
    cfg = load_config()
    labels = load_labels(split=split)  # type: ignore[arg-type]
    all_chunks = {lb.number: _chunks(cfg, lb.entry_id) for lb in labels}
    tokens = sum(len(c.indexed) for cs in all_chunks.values() for c in cs.values()) / 4
    planned = Decimal(0)
    for name in embedder_names:
        if name != "hashing":
            c = EMBEDDERS[name]
            cost = Decimal(tokens) * c.usd_per_mtok_in / 1_000_000
            planned += cost
            print(f"{name}: ~{tokens / 1e6:.1f}M tokens if nothing is cached, ~${cost:.3f}")
    for name in rerank_names:
        print(f"{name}: ~{len(labels) * 90_000 / 1e6:.1f}M tokens if nothing is cached, $0 (free)")
    print(budget.check(planned))
    if not run:
        print("dry run: hashing only. --run to call the real models.")
        embedder_names, rerank_names = ["hashing"], []
    embedders: dict[str, Embedder] = {
        n: HashingEmbedder() if n == "hashing" else build_embedder(EMBEDDERS[n])
        for n in embedder_names
    }
    rerankers = {n: build_reranker(RERANKERS[n]) for n in rerank_names}
    variants: dict[str, tuple[str, Variant]] = {}
    if blocks:  # small-to-big vs chunks, at the tokens each sends to the extraction
        e = embedder_names[-1]
        for r, rr in rerankers.items():
            assert rr is not None
            variants[f"chunks keep 6 ({r})"] = (e, rerank_variant(rr, keep=6))
            for keep in (1, 2, 3):
                variants[f"blocks keep {keep} ({r})"] = (e, blocks_variant(rr, keep))
    if sweep:  # how many candidates, and how many to keep after reranking
        e = embedder_names[-1]
        for n in (10, 20, 30, 50):
            variants[f"{e} top {n} (ceiling)"] = (e, ceiling_variant(n))
        for r, rr in rerankers.items():
            assert rr is not None
            for keep in (2, 4, 6, 8):
                variants[f"{r} keep {keep}"] = (e, rerank_variant(rr, keep=keep))
    for e in [] if sweep or blocks else embedders:
        variants[f"{e}"] = (e, graph_variant())
        for r, rr in rerankers.items():
            assert rr is not None
            variants[f"{e} + {r}"] = (e, rerank_variant(rr))
        if e != "hashing":  # what BM25 adds: the same, ranked by the embedding alone
            variants[f"{e} no BM25"] = (e, graph_variant(lexical_on=False))
            for r, rr in rerankers.items():
                assert rr is not None
                variants[f"{e} no BM25 + {r}"] = (e, rerank_variant(rr, lexical_on=False))
    found: dict[str, dict[str, list[bool]]] = {v: defaultdict(list) for v in variants}
    sizes: dict[str, list[int]] = {v: [] for v in variants}
    try:
        for label in labels:
            chunks: dict[str, Chunk] = all_chunks[label.number]
            if not chunks:
                continue
            small = [c for c in chunks.values() if not c.page_breaks and ":b" not in c.id]
            known = dict(chunks)  # what a shown id may be: chunks and, for blocks, blocks
            PARENTS.clear()
            if blocks:
                for pdf in local_documents(cfg.analysis.pliegos_dir, label.entry_id):
                    pages = read_pdf(pdf)
                    bs = parent_blocks(pdf.stem, pages, BLOCK_TOKENS * CHARS_PER_TOKEN)
                    known |= {b.id: b for b in bs}
                    PARENTS.update(parent_of([c for c in small if c.doc == pdf.stem], bs))
            for ename, embedder in embedders.items():
                index = await HybridIndex.build(small, embedder)
                for vname, (e, variant) in variants.items():
                    if e != ename:
                        continue
                    shown = {g.name: await variant(index, g) for g in GROUPS}
                    # tokens the extraction reads: each group's call gets its own chunks
                    sizes[vname].append(
                        sum(len(known[i].text) for ids in shown.values() for i in ids)
                        // CHARS_PER_TOKEN
                    )
                    for name, gold in label.fields.items():
                        if not isinstance(gold.where, Where) or gold.where.waived:
                            continue
                        w = gold.where
                        holding = {
                            cid
                            for cid, c in known.items()
                            if c.doc == w.doc and w.page in c.pages and quote_in(w.quote, c.text)
                        }
                        if holding:
                            found[vname][name].append(bool(holding & shown[GROUP_OF[name]]))
    finally:
        calls: list[Call] = []
        for client in [*embedders.values(), *rerankers.values()]:
            if isinstance(client, APIEmbedder | VoyageReranker):
                calls += client.calls
                await client.aclose()
        if calls:
            spent = budget.record(calls, run_id="retrieval-eval")
            used = sum(c.input_tokens for c in calls)
            print(f"API: {len(calls)} requests, {used:,} tokens, ${spent:.4f}")
    names = sorted({n for v in found.values() for n in v})
    print(f"{'field':22}" + "".join(f"{v[:24]:>26}" for v in variants))
    for n in names:
        row = f"{n:22}"
        for v in variants:
            xs = found[v][n]
            row += (
                f"{sum(xs):>12}/{len(xs):<3} {sum(xs) / len(xs):>5.0%}    " if xs else f"{'—':>26}"
            )
        print(row)
    total = f"{'ALL':22}"
    for v in variants:
        xs = [x for n in names for x in found[v][n]]
        total += f"{sum(xs):>12}/{len(xs):<3} {sum(xs) / len(xs):>5.0%}    "
    print(total)
    print(
        f"{'tokens read / tender':22}"
        + "".join(f"{sum(x) / len(x):>17,.0f}         " for x in sizes.values())
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    p.add_argument(
        "--embedders",
        default="hashing",
        help="comma-separated: hashing,openai,voyage-4,voyage-4-large",
    )
    p.add_argument(
        "--rerank", default="", help="comma-separated: rerank-2.5,rerank-2.5-lite,rerank-3"
    )
    p.add_argument("--run", action="store_true", help="call the real models (cached afterwards)")
    p.add_argument("--sweep", action="store_true", help="candidates ceiling and keep-k sweep")
    p.add_argument("--blocks", action="store_true", help="small-to-big vs chunks")
    a = p.parse_args()
    asyncio.run(
        main(
            None if a.split == "all" else a.split,
            [e for e in a.embedders.split(",") if e],
            [r for r in a.rerank.split(",") if r],
            a.run,
            a.sweep,
            a.blocks,
        )
    )
