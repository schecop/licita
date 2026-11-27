"""Each certification requirement cites its own line of the pliego (FAILURES.md, 26 Nov): the
`certifications` field carries one citation for the whole list, and every check used to reuse it,
so a code no-go on ISO 45001 quoted the ENS sentence."""

from __future__ import annotations

from pathlib import Path

from licita.decide.requirements import cert_citation, check_requirements
from licita.documents.chunk import Chunk
from licita.extract.citations import Citation, FieldResult, quote_in
from licita.profile import load_profile

PROFILE = load_profile(Path("data/company/profile.yaml"))  # ISO 9001, ISO 27001, ENS medio

PAGE_5 = (
    "13.1 CAPACIDAD\nLa empresa licitadora debe estar en posesión de la Certificación de "
    "conformidad con el Esquema Nacional de Seguridad, de categoría MEDIA o superior.\n"
)
PAGE_6 = (
    "13.3 SOLVENCIA TÉCNICA\n▪   Sistema de gestión: Se exigirá la certificación ISO/IEC 27001 "
    "en vigor. ▪   Certificaciones en vigor a la fecha de finalización del plazo de "
    "presentación de ofertas, emitidas por entidad acreditada por ENAC. La certificación "
    "FIWAREReady deberá haber sido otorgada por la FIWARE Foundation.\n"
    "o  ISO 45001. o  ISO 14001.\no  IEC 62443-3-3.\no  IEC 62443-4-1.\n"
)
BLOCK = Chunk("PCAP:b1", "PCAP", 5, PAGE_5 + PAGE_6, page_breaks=((len(PAGE_5), 6),))
CHUNKS = {BLOCK.id: BLOCK}
FIELD_QUOTE = (
    "La empresa licitadora debe estar en posesión de la Certificación de conformidad con el "
    "Esquema Nacional de Seguridad"
)
FIELD_CITE = Citation("PCAP:b1", "PCAP", 5, FIELD_QUOTE)
CERTS = ["ENS categoría MEDIA", "ISO/IEC 27001", "ISO 45001", "IEC 62443-3-3", "IEC 62443-4-1"]


def _reqs(certs: list[str], chunks: dict[str, Chunk] | None = CHUNKS) -> dict[str, object]:
    fields = {"certifications": FieldResult("certifications", certs, "verified", FIELD_CITE)}
    return {
        r.name.removeprefix("certification "): r
        for r in check_requirements(fields, PROFILE, None, chunks)
    }


def test_each_certification_quotes_its_own_line_on_its_own_page() -> None:
    reqs = _reqs(CERTS)
    ens, iso = reqs["ENS categoría MEDIA"], reqs["ISO/IEC 27001"]
    assert ens.verdict == "pass" and ens.citation.page == 5  # type: ignore[attr-defined]
    assert "Esquema Nacional de Seguridad" in ens.citation.quote  # type: ignore[attr-defined]
    assert iso.verdict == "pass" and "ISO/IEC 27001" in iso.citation.quote  # type: ignore[attr-defined]
    assert iso.citation.page == 6  # type: ignore[attr-defined]
    for r in reqs.values():
        assert quote_in(r.citation.quote, BLOCK.text)  # type: ignore[attr-defined]  # verbatim


def test_a_list_item_is_quoted_under_the_bullet_that_asks_for_the_list() -> None:
    reqs = _reqs(CERTS)
    q45001 = reqs["ISO 45001"].citation.quote  # type: ignore[attr-defined]
    assert reqs["ISO 45001"].verdict == "fail"  # type: ignore[attr-defined]
    assert q45001.startswith("Certificaciones en vigor") and q45001.endswith("… ISO 45001.")
    assert "FIWARE" not in q45001  # not the later remark in the same paragraph
    # one standard's parts are told apart: 62443-3-3 is not 62443-4-1
    assert reqs["IEC 62443-3-3"].citation.quote.endswith("IEC 62443-3-3.")  # type: ignore[attr-defined]
    assert reqs["IEC 62443-4-1"].citation.quote.endswith("IEC 62443-4-1.")  # type: ignore[attr-defined]


# 20958050, PCAP p. 8: Word's second-level bullet is a lowercase "o", which reads as "or"
SOC_TEXT = (
    "•  Las empresas licitadoras deberán acreditar también, que disponen de las siguientes "
    "certificaciones vigentes a la fecha de presentación de su oferta:\n"
    "o  Certificación de conformidad con el Esquema Nacional de Seguridad, como mínimo en "
    "categoría media.\n"
    "o  Certificación de que el Centro de Operaciones de Ciberseguridad (SOC) del licitador "
    "está integrado en la Red Nacional de SOC (RNS) coordinada por el CCN-CERT, como mínimo en "
    'nivel "Plata"\n'
)


def test_an_o_bulleted_item_is_quoted_with_its_list_so_it_never_reads_as_or() -> None:
    block = Chunk("PCAP:b2", "PCAP", 8, SOC_TEXT)
    field = Citation("PCAP:b2", "PCAP", 8, "Certificación de conformidad con el Esquema")
    rns = "Red Nacional de SOC (RNS) coordinada por el CCN-CERT nivel PLATA"
    for cert in ("ENS categoría MEDIA", rns):
        c = cert_citation(cert, field, {block.id: block})
        assert c is not None and quote_in(c.quote, SOC_TEXT)  # verbatim
        assert c.quote.startswith("Las empresas licitadoras deberán acreditar también")
        assert " … Certificación de" in c.quote and not c.quote.startswith("o ")
    assert "Red Nacional de SOC" in cert_citation(rns, field, {block.id: block}).quote  # type: ignore[union-attr]


def test_a_fail_whose_clause_is_not_found_cannot_discard() -> None:
    reqs = _reqs(["ISO 22301"])  # the company lacks it, and no line of the block names it
    r = reqs["ISO 22301"]
    assert r.verdict == "open" and r.citation is None  # type: ignore[attr-defined]
    assert "no clause found" in r.reason  # type: ignore[attr-defined]


def test_without_the_chunks_the_field_quote_is_the_only_text() -> None:
    # the ENS is named in the field's own quote: it keeps it; ISO 45001 is not: open, uncited
    reqs = _reqs(["ENS categoría MEDIA", "ISO 45001"], chunks=None)
    assert reqs["ENS categoría MEDIA"].citation.quote == FIELD_QUOTE  # type: ignore[attr-defined]
    assert reqs["ISO 45001"].verdict == "open"  # type: ignore[attr-defined]
    assert cert_citation("ISO 45001", FIELD_CITE) is None
