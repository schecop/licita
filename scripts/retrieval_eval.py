"""Retrieval recall per field against the labels, for several retrieval variants. No model calls.

    uv run python scripts/retrieval_eval.py [--split dev|heldout|all]

For each labelled field with a place (doc, page, quote), a variant "retrieves" it when a chunk on
that page holding the quote is among the chunks that variant would show the extraction for the
field's group. Choosing a variant on dev and checking it on heldout keeps the choice honest.
"""

from __future__ import annotations

import argparse
import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable

from licita.config import load_config
from licita.documents.chunk import Chunk
from licita.evals.labels import Where, load_labels
from licita.evals.run import _chunks
from licita.extract.citations import quote_in
from licita.extract.fields import GROUPS
from licita.retrieval.embed import HashingEmbedder
from licita.retrieval.hybrid import HybridIndex

GROUP_OF = {f.name: g.name for g in GROUPS for f in g.fields}
QUERY = {g.name: g.query for g in GROUPS}

Variant = Callable[[HybridIndex, str], Awaitable[set[str]]]


def k_variant(k: int, extra: dict[str, list[tuple[str, int]]] | None = None) -> Variant:
    """The group's query at k, plus optional extra queries (query, k) for some groups."""

    async def run(index: HybridIndex, group: str) -> set[str]:
        ids = {h.chunk.id for h in await index.search(QUERY[group], k)}
        for q, kk in (extra or {}).get(group, []):
            ids |= {h.chunk.id for h in await index.search(q, kk)}
        return ids

    return run


OBJECT_Q = (
    "objeto del contrato tiene por objeto el objeto es la contratación de definición del objeto"
)
PLACE_Q = (
    "lugar de ejecución lugar de prestación se prestará se realizarán en las dependencias "
    "instalaciones sede del adjudicatario presencial remoto telemática desplazamiento"
)
DURATION_Q = (
    "duración del contrato plazo de ejecución años meses prórroga prórrogas duración máxima"
)
CERT_Q = (
    "certificación certificado en vigor ISO UNE-EN ISO esquema nacional de seguridad ENS "
    "categoría media alta partner fabricante"
)
STAFF_Q = "medios personales adscripción perfiles equipo mínimo experiencia mínima titulación"

VARIANTS: dict[str, Variant] = {
    "current (k=8)": k_variant(8),
    "k=12": k_variant(12),
    "k=8 + field queries (4 each)": k_variant(
        8,
        {
            "scope": [(OBJECT_Q, 4), (PLACE_Q, 4), (STAFF_Q, 4)],
            "economics": [(DURATION_Q, 4)],
        },
    ),
    "k=8 + field + cert queries": k_variant(
        8,
        {
            "scope": [(OBJECT_Q, 4), (PLACE_Q, 4), (STAFF_Q, 4)],
            "economics": [(DURATION_Q, 4)],
            "solvency": [(CERT_Q, 4)],
        },
    ),
    "k=6 + field queries (4 each)": k_variant(
        6,
        {
            "scope": [(OBJECT_Q, 4), (PLACE_Q, 4), (STAFF_Q, 4)],
            "economics": [(DURATION_Q, 4)],
        },
    ),
}


async def main(split: str | None) -> None:
    cfg = load_config()
    found: dict[str, dict[str, list[bool]]] = {v: defaultdict(list) for v in VARIANTS}
    sizes: dict[str, list[int]] = {v: [] for v in VARIANTS}
    for label in load_labels(split=split):  # type: ignore[arg-type]
        chunks: dict[str, Chunk] = _chunks(cfg, label.entry_id)
        if not chunks:
            continue
        index = await HybridIndex.build(list(chunks.values()), HashingEmbedder())
        for vname, variant in VARIANTS.items():
            shown: dict[str, set[str]] = {}
            for g in GROUPS:
                shown[g.name] = await variant(index, g.name)
            sizes[vname].append(sum(len(s) for s in shown.values()))
            for name, gold in label.fields.items():
                if not isinstance(gold.where, Where) or gold.where.waived:
                    continue
                w = gold.where
                holding = {
                    cid
                    for cid, c in chunks.items()
                    if c.doc == w.doc and c.page == w.page and quote_in(w.quote, c.text)
                }
                if holding:
                    found[vname][name].append(bool(holding & shown[GROUP_OF[name]]))
    names = sorted({n for v in found.values() for n in v})
    head = f"{'field':22}" + "".join(f"{v[:26]:>28}" for v in VARIANTS)
    print(head)
    for n in names:
        row = f"{n:22}"
        for v in VARIANTS:
            xs = found[v][n]
            row += (
                f"{sum(xs):>12}/{len(xs):<3} {sum(xs) / len(xs):>6.0%}     " if xs else f"{'—':>28}"
            )
        print(row)
    total = f"{'ALL':22}"
    for v in VARIANTS:
        xs = [x for n in names for x in found[v][n]]
        total += f"{sum(xs):>12}/{len(xs):<3} {sum(xs) / len(xs):>6.0%}     "
    print(total)
    print(
        f"{'chunks shown / tender':22}"
        + "".join(f"{sum(s) / len(s):>16.1f}            " for s in sizes.values())
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--split", choices=["dev", "heldout", "all"], default="dev")
    a = p.parse_args()
    asyncio.run(main(None if a.split == "all" else a.split))
