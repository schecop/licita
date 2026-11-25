"""Form checkboxes are drawings, not characters: text extraction lost them and an unticked means
of solvency read as required (20823692, a false code no-go; E20b). They come back as ☒ / ☐."""

from __future__ import annotations

import re
from pathlib import Path

import pymupdf

from licita.documents.pdf import TICKED, UNTICKED, checkboxes, read_pdf


def _box(page: pymupdf.Page, x: float, y: float, ticked: bool) -> None:
    r = pymupdf.Rect(x, y, x + 8, y + 8)
    page.draw_rect(r, color=(0, 0, 0), width=0.5)
    if ticked:  # the X, as the real pliegos draw it: two strokes inside the square
        page.draw_line(r.tl, r.br, color=(0, 0, 0), width=0.5)
        page.draw_line(r.tr, r.bl, color=(0, 0, 0), width=0.5)


def _pdf(tmp_path: Path) -> Path:
    doc = pymupdf.open()
    page = doc.new_page()
    # box before its label, as in a solvency annex
    _box(page, 72, 100, ticked=True)
    page.insert_text((86, 108), "a) Declaración sobre el volumen anual de negocios.", fontsize=10)
    _box(page, 72, 130, ticked=False)
    page.insert_text((86, 138), "b) Póliza de seguro de indemnización.", fontsize=10)
    # boxes between words, as in a cuadro de características
    page.insert_text((72, 168), "Lotes: SI", fontsize=10)
    _box(page, 118, 160, ticked=False)
    page.insert_text((132, 168), "/ NO", fontsize=10)
    _box(page, 156, 160, ticked=True)
    plain = doc.new_page()
    plain.insert_text((72, 100), "Una página sin casillas.", fontsize=10)
    path = tmp_path / "form.pdf"
    doc.save(path)
    return path


def test_ticked_and_unticked_boxes_are_found(tmp_path: Path) -> None:
    with pymupdf.open(_pdf(tmp_path)) as doc:
        assert [b.ticked for b in checkboxes(doc[0])] == [True, False, False, True]
        assert checkboxes(doc[1]) == []


def test_the_marks_go_where_the_boxes_are_and_nothing_else_moves(tmp_path: Path) -> None:
    pages = read_pdf(_pdf(tmp_path))
    text = pages[0].text
    assert f"{TICKED} a) Declaración" in text
    assert f"{UNTICKED} b) Póliza" in text
    assert f"SI {UNTICKED}" in text and f"NO {TICKED}" in text
    with pymupdf.open(_pdf(tmp_path)) as doc:  # a page without boxes is extracted as before
        assert pages[1].text == doc[1].get_text("text", sort=True)


def test_hard_placements_land_on_their_own_box(tmp_path: Path) -> None:
    """Three cases the first version got wrong on real pliegos (25 Nov): two boxes of one line
    2 pt apart in height, two boxes sharing a word ("Sí."), the same words on two lines."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 108), "Ordinaria", fontsize=10)
    _box(page, 122, 102, ticked=True)  # 2 pt lower than the next box of the same line
    page.insert_text((136, 108), "/ Urgente", fontsize=10)
    _box(page, 182, 100, ticked=False)
    page.insert_text((72, 138), "MODIFICACIÓN: ", fontsize=10)
    _box(page, 150, 130, ticked=False)
    page.insert_text((164, 138), "Sí.", fontsize=10)
    _box(page, 184, 130, ticked=True)
    page.insert_text((198, 138), "No.", fontsize=10)
    _box(page, 72, 160, ticked=True)
    page.insert_text((86, 168), "Compromiso de adscripción de medios personales.", fontsize=10)
    _box(page, 72, 190, ticked=False)
    page.insert_text((86, 198), "Compromiso de adscripción de medios materiales.", fontsize=10)
    path = tmp_path / "hard.pdf"
    doc.save(path)
    text = re.sub(r"[ \t]+", " ", read_pdf(path)[0].text)
    assert f"Ordinaria {TICKED} / Urgente {UNTICKED}" in text
    assert f"MODIFICACIÓN: {UNTICKED} Sí. {TICKED} No." in text
    assert f"{TICKED} Compromiso de adscripción de medios personales" in text
    assert f"{UNTICKED} Compromiso de adscripción de medios materiales" in text
    assert f"{TICKED} {UNTICKED}" not in text and f"{UNTICKED} {TICKED}" not in text
