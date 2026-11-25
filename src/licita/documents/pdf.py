"""PDF -> text per page, with PyMuPDF. The page number is what a citation points to.

`sort=True` reads blocks top-to-bottom, left-to-right, so two-column layouts and headers come out
in reading order instead of creation order. A page with almost no text is most likely a scan:
it is kept (its number still exists) and flagged, never silently dropped, so a missing answer can
be traced to "the clause was in a scanned annex" rather than to retrieval.

Signature stamps printed vertically in a page margin ("FIRMADO", the signer with date and time,
"Puede comprobar la autenticidad de esta copia mediante CSV: ...") are left out: sorted reading
order interleaves their words into the body's lines ("...mejor ejercicio dentro de esta de los
tres últimos..."), so a model's clean quote of the clause no longer matched the text (FAILURES.md,
23 Nov). Only rotated text inside a narrow band at the left or right edge is dropped; rotated
text in the body (a table's vertical headers) is kept.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

SCANNED_BELOW = 40  # characters of text on a page under which it is treated as a scan
MARGIN_BAND = 0.12  # share of the page width at each edge where a vertical stamp may sit


@dataclass(frozen=True)
class Page:
    number: int  # 1-based, as a person reads it in a PDF viewer
    text: str

    @property
    def scanned(self) -> bool:
        return len(self.text.strip()) < SCANNED_BELOW


def body_rect(page: pymupdf.Page) -> pymupdf.Rect:
    """The page without the edge bands that hold vertical text (margin stamps)."""
    rect = pymupdf.Rect(page.rect)
    width = rect.width
    left, right = rect.x0, rect.x1
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            if abs(line["dir"][0]) > 0.5:  # horizontal enough: body text
                continue
            x0, _, x1, _ = line["bbox"]
            if x1 <= rect.x0 + MARGIN_BAND * width:
                left = max(left, x1 + 1)
            elif x0 >= rect.x1 - MARGIN_BAND * width:
                right = min(right, x0 - 1)
    return pymupdf.Rect(left, rect.y0, right, rect.y1)


BOX_MIN, BOX_MAX = 5.0, 14.0  # side of a form checkbox, in points
TICKED, UNTICKED = "☒", "☐"


@dataclass(frozen=True)
class Checkbox:
    rect: pymupdf.Rect
    ticked: bool


def checkboxes(page: pymupdf.Page) -> list[Checkbox]:
    """Form checkboxes drawn on the page: a small stroked square, ticked when lines (an X) or a
    fill sit inside it. They are drawings, not characters, so text extraction loses them and an
    unticked means of solvency read as required (20823692, a false code no-go; E20b)."""
    drawings = page.get_drawings()
    boxes, marks = [], []
    for d in drawings:
        r = d["rect"]
        kinds = [i[0] for i in d["items"]]
        square = BOX_MIN <= r.width <= BOX_MAX and abs(r.width - r.height) <= 1.5
        if square and kinds == ["re"] and d.get("color") is not None and d.get("fill") is None:
            boxes.append(r)
        elif "l" in kinds and r.width <= BOX_MAX + 1 and r.height <= BOX_MAX + 1:
            marks.append(r)
    out = []
    for b in boxes:
        inside = pymupdf.Rect(b.x0 - 1, b.y0 - 1, b.x1 + 1, b.y1 + 1)
        ticked = sum(1 for m in marks if inside.contains(m)) >= 2
        out.append(Checkbox(b, ticked))
    return out


def _anchor(box: pymupdf.Rect, words: list[tuple[Any, ...]]) -> tuple[str, str, bool] | None:
    """The words around a box on its line, as a regex and where the mark goes: between the word
    before and the word after ("SI ☒ / NO"), or before the first words of the line ("☒ a)
    Declaración..."). None if the box sits alone on its line."""
    cy = (box.y0 + box.y1) / 2
    line = sorted((w for w in words if w[1] <= cy <= w[3]), key=lambda w: w[0])
    before = [w for w in line if w[2] <= box.x0 + 1]
    after = [w for w in line if w[0] >= box.x1 - 1]
    if before and after:
        return re.escape(before[-1][4]) + r"(\s+)" + re.escape(after[0][4]), "between", True
    if len(after) >= 2:
        return re.escape(after[0][4]) + r"\s+" + re.escape(after[1][4]), "before", True
    if after:
        return re.escape(after[0][4]), "before", True
    if before:
        return re.escape(before[-1][4]), "after", True
    return None


def mark_checkboxes(page: pymupdf.Page, text: str, clip: pymupdf.Rect) -> tuple[str, int, int]:
    """The page text with ☒ / ☐ where each checkbox is, and how many were placed and missed.
    Only the boxes' places change: every other character stays as extracted, so chunks, quotes
    and citations on pages without boxes are untouched (checked against a snapshot, E22)."""
    boxes = [b for b in checkboxes(page) if clip.intersects(b.rect)]
    if not boxes:
        return text, 0, 0
    words = page.get_text("words", clip=clip, sort=True)
    placed = missed = 0
    at = 0
    for b in _reading_order(boxes):
        found = _anchor(b.rect, words)
        mark = TICKED if b.ticked else UNTICKED
        m = None
        if found:
            pattern, where, _ = found
            # forward only, past the last anchor used: two boxes before two "Compromiso de"
            # lines must not both land on the first (a misplaced mark misleads more than a
            # missing one, so a box whose anchor is not found ahead is left out)
            m = re.compile(pattern).search(text, at)
        if m is None:
            missed += 1
            continue
        # the search goes on just past the mark: far enough not to find the same anchor again,
        # near enough that the next box may share a word with this one ("CONTRATO: ☐ Sí. ☒ No.")
        if where == "between":
            pos = m.start(1)
            text = text[:pos] + f" {mark}" + text[pos:]
            at = pos + 2
        elif where == "before":
            pos = m.start()
            text = text[:pos] + f"{mark} " + text[pos:]
            at = pos + 3
        else:
            pos = m.end()
            text = text[:pos] + f" {mark}" + text[pos:]
            at = pos + 2
        placed += 1
    return text, placed, missed


LINE_TOLERANCE = 4.0  # points: boxes whose centres differ less sit on the same line


def _reading_order(boxes: list[Checkbox]) -> list[Checkbox]:
    """Top to bottom by line, left to right within a line: two boxes of one line can sit 2 pt
    apart in height, and sorting by height alone put "Urgente" before "Ordinaria"."""
    lines: list[list[Checkbox]] = []
    for b in sorted(boxes, key=lambda b: (b.rect.y0 + b.rect.y1) / 2):
        cy = (b.rect.y0 + b.rect.y1) / 2
        last = lines[-1] if lines else None
        if last and abs(cy - (last[0].rect.y0 + last[0].rect.y1) / 2) <= LINE_TOLERANCE:
            last.append(b)
        else:
            lines.append([b])
    return [b for line in lines for b in sorted(line, key=lambda b: b.rect.x0)]


def read_pdf(path: Path) -> list[Page]:
    with pymupdf.open(path) as doc:
        pages = []
        for i, page in enumerate(doc):
            clip = body_rect(page)
            text = page.get_text("text", sort=True, clip=clip)
            text, _, _ = mark_checkboxes(page, text, clip)
            pages.append(Page(i + 1, text))
        return pages
