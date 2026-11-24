"""How the extraction request reads (E15): XML fragments keep the text quotable as it is."""

from __future__ import annotations

from licita.documents.chunk import Chunk
from licita.extract.extractor import PLAIN, ReadingStyle, render_request
from licita.extract.fields import GROUPS
from licita.retrieval.hybrid import Hit


def _hit(text: str, section: str = 'Cláusula 4 "Solvencia"') -> Hit:
    return Hit(
        Chunk("PCAP:b3", "PCAP", 6, text, section=section, page_breaks=((10, 7),)), 0.0, None, 0
    )


def test_xml_fragments_carry_id_doc_pages_and_section() -> None:
    text = "Volumen anual de negocios > 90.000 € & seguro"
    req = render_request(GROUPS[0], [_hit(text)], "tool", ReadingStyle(status=True, xml=True))
    assert req.startswith("<pliego>\n<fragmento ")
    assert 'id="PCAP:b3" doc="PCAP" paginas="6-7"' in req
    assert 'seccion="Cláusula 4 &quot;Solvencia&quot;"' in req  # attributes escaped
    assert f"\n{text}\n</fragmento>" in req  # the text is not: it must be quotable verbatim
    assert "</pliego>" in req


def test_the_plain_request_is_unchanged() -> None:
    req = render_request(GROUPS[0], [_hit("texto")], "tool", PLAIN)
    assert req.startswith("Fragmentos de los pliegos:\n\n[PCAP:b3]")
    assert "<fragmento" not in req
