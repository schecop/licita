"""Small-to-big: parent blocks across pages, the page of a quote, chunk -> block, lifting."""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import Sequence

from licita.documents.blocks import parent_blocks, parent_of
from licita.documents.chunk import Chunk, chunk_pages
from licita.documents.pdf import Page
from licita.extract.citations import check_field
from licita.extract.fields import Field, FieldGroup
from licita.graph import group_hits
from licita.retrieval.embed import HashingEmbedder
from licita.retrieval.hybrid import HybridIndex

P1 = (
    "8. Solvencia\n"
    "8.1. Solvencia económica\n"
    "Se exigirá solvencia económica y financiera mediante el volumen anual de negocios del\n"
    "licitador en el mejor ejercicio de los tres últimos, que deberá ser igual o superior a\n"
)
P2 = (
    "300.000 euros, o bien mediante un seguro de responsabilidad civil por importe de\n"
    "200.000 euros.\n"
    "\n"
    "9. Criterios de adjudicación\n"
    "Oferta económica: 60 puntos.\n"
)


def pages() -> list[Page]:
    return [Page(1, P1), Page(2, P2)]


def test_a_block_runs_over_the_page_break_and_cites_the_right_page() -> None:
    blocks = parent_blocks("PCAP", pages(), max_chars=8000)
    solvency = next(b for b in blocks if "volumen anual" in b.text)
    # the condition and its amount, split by the page break, are one block
    assert "300.000 euros" in solvency.text and solvency.pages == (1, 2)
    assert solvency.page_of("volumen anual de negocios") == 1
    assert solvency.page_of("seguro de responsabilidad civil") == 2
    # a quote over the break is on the page where it starts
    assert solvency.page_of("igual o superior a 300.000 euros") == 1
    assert solvency.render().startswith(f"[{solvency.id}] (PCAP, págs. 1-2)")

    raw = {"value": 1, "chunk_id": solvency.id, "quote": "seguro de responsabilidad civil"}
    result = check_field("economic_solvency", raw, {solvency.id: solvency})
    assert result.check == "verified" and result.citation and result.citation.page == 2


def test_a_long_section_is_cut_into_overlapping_windows_of_whole_paragraphs() -> None:
    paragraphs = [f"Apartado {i}. " + "Texto de la cláusula. " * 20 for i in range(12)]
    page = Page(1, "5. Obligaciones\n" + "\n\n".join(paragraphs))
    blocks = parent_blocks("PPT", [page], max_chars=2000, overlap_chars=600)
    assert len(blocks) > 1 and all(len(b.text) <= 2000 + 600 for b in blocks)
    # each window after the first starts with the end of the one before
    for a, b in itertools.pairwise(blocks):
        assert b.text.split("\n")[0] in a.text


def test_every_chunk_maps_to_the_block_that_holds_it() -> None:
    chunks = chunk_pages("PCAP", pages(), max_chars=200)
    blocks = parent_blocks("PCAP", pages(), max_chars=8000)
    parent = parent_of(chunks, blocks)
    assert set(parent) == {c.id for c in chunks}
    for c in chunks:
        assert c.text[:40] in parent[c.id].text


def test_with_parents_the_search_returns_blocks_once_each() -> None:
    chunks = chunk_pages("PCAP", pages(), max_chars=200)
    blocks = parent_blocks("PCAP", pages(), max_chars=8000)
    parents = parent_of(chunks, blocks)
    index = asyncio.run(HybridIndex.build(chunks, HashingEmbedder()))

    class FirstFirst:
        model = "fake"

        async def rerank(self, query: str, documents: Sequence[str]) -> list[int]:
            return list(range(len(documents)))

    group = FieldGroup("g", "solvencia volumen anual seguro", (Field("x", {}, ""),))
    hits = asyncio.run(group_hits(index, group, 8, FirstFirst(), 20, 2, parents))
    ids = [h.chunk.id for h in hits]
    assert all(":b" in i for i in ids) and len(ids) == len(set(ids))
    assert any("300.000 euros" in h.chunk.text for h in hits)


def test_a_one_page_chunk_keeps_its_page() -> None:
    c = Chunk("PCAP:p3:0", "PCAP", 3, "Plazo de ejecución: 12 meses.")
    assert c.pages == (3,) and c.page_of("12 meses") == 3
