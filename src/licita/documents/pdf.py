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

from dataclasses import dataclass
from pathlib import Path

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


def read_pdf(path: Path) -> list[Page]:
    with pymupdf.open(path) as doc:
        return [
            Page(i + 1, page.get_text("text", sort=True, clip=body_rect(page)))
            for i, page in enumerate(doc)
        ]
