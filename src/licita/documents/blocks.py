"""Parent blocks for small-to-big retrieval: whole sections of the pliego, across pages.

    search  over small chunks (licita.documents.chunk, ~250 tokens): precise matches
    read    their parent blocks (here, up to ~2,000 tokens): the clause with its context

A small chunk finds "por importe igual o superior a 300.000 euros"; its block carries the
sentence above it ("Se exigirá solvencia económica...") and the "o bien" below it, and a table's
rows travel with its header. The reranker and the extraction read blocks, not chunks (decided
22 Nov, docs/adr/0006).

How blocks are cut, from the same cleaned paragraphs and headings as the chunks:
- a block is a run of whole sections (a heading and the paragraphs under it), across pages;
- consecutive sections are packed into one block up to `max_chars`; a new top-level clause
  starts a new block once the current one is at least half full, so small neighbouring
  sections (the cuadro's "C. Presupuesto", "D. Valor estimado") stay together;
- a section longer than `max_chars` is cut into windows of whole paragraphs, each starting
  with the last ~`overlap_chars` of the one before, so a clause cut at a window edge is whole
  in one of them;
- each block records where every later page starts (`Chunk.page_breaks`): a quote's page is
  the page its text is on, so citations keep their exact page.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from licita.documents.chunk import Chunk, _paragraphs, _pieces, heading, repeated_lines
from licita.documents.pdf import Page
from licita.retrieval.text import fold

CHARS_PER_TOKEN = 4  # Spanish legal text with Claude/Voyage tokenizers: ~4-4.5 (measured 22 Nov)


@dataclass(frozen=True)
class _Para:
    page: int
    text: str
    section: str  # heading path in force at this paragraph
    top: str  # the top-level part of that path: a new value starts a new clause
    is_heading: bool


def _stream(pages: Sequence[Page], max_chars: int) -> list[_Para]:
    drop = repeated_lines(pages)
    path: dict[int, str] = {}
    out: list[_Para] = []
    for page in pages:
        for p, is_heading in _paragraphs(page.text, drop):
            if is_heading and (h := heading(p)):
                depth, title = h
                path = {d: t for d, t in path.items() if d < depth} | {depth: title}
            section = " > ".join(path[d] for d in sorted(path))
            top = " > ".join(path[d] for d in sorted(path) if d <= 1)
            for piece in _pieces(p, max_chars):
                out.append(_Para(page.number, piece, section, top, is_heading))
    return out


def _sections(paras: list[_Para]) -> list[list[_Para]]:
    """Runs of paragraphs, a new run at every heading."""
    runs: list[list[_Para]] = []
    for p in paras:
        if p.is_heading or not runs:
            runs.append([])
        runs[-1].append(p)
    return runs


def _size(paras: Sequence[_Para]) -> int:
    return sum(len(p.text) + 1 for p in paras)


def _block(doc: str, n: int, paras: Sequence[_Para]) -> Chunk:
    text = ""
    breaks: list[tuple[int, int]] = []
    for p in paras:
        if text and p.page != (breaks[-1][1] if breaks else paras[0].page):
            breaks.append((len(text) + 1, p.page))
        text = f"{text}\n{p.text}" if text else p.text
    return Chunk(f"{doc}:b{n}", doc, paras[0].page, text, paras[0].section, tuple(breaks))


def parent_blocks(
    doc: str, pages: Iterable[Page], max_chars: int = 8000, overlap_chars: int = 800
) -> list[Chunk]:
    pages = [p for p in pages if not p.scanned]
    blocks: list[list[_Para]] = []
    current: list[_Para] = []

    def flush() -> None:
        nonlocal current
        if current:
            blocks.append(current)
            current = []

    for run in _sections(_stream(pages, max_chars)):
        new_clause = bool(current) and run[0].top != current[-1].top
        if current and (
            _size(current) + _size(run) > max_chars
            or (new_clause and _size(current) >= max_chars // 2)
        ):
            flush()
        if _size(run) <= max_chars:
            current += run
            continue
        # a section longer than a block: windows of whole paragraphs, overlapping
        for p in run:
            if current and _size(current) + len(p.text) + 1 > max_chars:
                tail: list[_Para] = []
                for q in reversed(current):
                    if _size(tail) + len(q.text) + 1 > overlap_chars:
                        break
                    tail.insert(0, q)
                flush()
                current = tail
            current.append(p)
    flush()
    return [_block(doc, n, b) for n, b in enumerate(blocks)]


def parent_of(chunks: Sequence[Chunk], blocks: Sequence[Chunk]) -> dict[str, Chunk]:
    """Small chunk id -> the block that holds it: same document, a page the block covers, and
    the chunk's opening words in the block's text (the first such block when two overlap)."""
    folded = [(b, set(b.pages), fold(b.text)) for b in blocks]
    out: dict[str, Chunk] = {}
    for c in chunks:
        head = fold(c.text)[:60]
        for b, pages, text in folded:
            if b.doc == c.doc and c.page in pages and head in text:
                out[c.id] = b
                break
    return out
