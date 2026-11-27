from __future__ import annotations

from pathlib import Path

from licita.decide.requirements import check_requirements
from licita.documents.chunk import Chunk
from licita.extract.citations import FieldResult, check_field, quote_in
from licita.placsp.feed import FeedPage
from licita.profile import load_profile

PROFILE = load_profile(Path("data/company/profile.yaml"))
CID = "PCAP:p2:0"
TEXT = (
    "4. SOLVENCIA ECONÓMICA\nLos licitadores deberán acreditar un volumen anual de negocios\n"
    "por importe igual o superior a 360.000,00 euros."
)
CHUNKS = {"PCAP:p2:0": Chunk("PCAP:p2:0", "PCAP", 2, TEXT)}


def test_quote_matches_across_case_accents_line_breaks_and_ellipsis() -> None:
    assert quote_in("solvencia economica", TEXT)
    assert quote_in("volumen anual de negocios por importe", TEXT)
    assert quote_in("deberán acreditar ... 360.000,00 euros", TEXT)
    assert not quote_in("360.000,00 euros ... deberán acreditar", TEXT)  # order matters
    assert not quote_in("", TEXT)


def test_field_checks() -> None:
    def check(raw: dict[str, object]) -> str:
        return check_field("f", raw, CHUNKS).check

    assert (
        check({"value": 360000, "chunk_id": "PCAP:p2:0", "quote": "360.000,00 euros"}) == "verified"
    )
    assert check({"value": None, "chunk_id": None, "quote": None}) == "not_found"
    assert check({"value": 360000, "chunk_id": None, "quote": None}) == "uncited"
    assert (
        check({"value": 1, "chunk_id": "PCAP:p9:9", "quote": "360.000,00 euros"}) == "unknown_chunk"
    )
    assert check({"value": 1, "chunk_id": "PCAP:p2:0", "quote": "1.000.000 euros"}) == "bad_quote"
    # the id as the request prints it, brackets included (seen on a real run)
    assert (
        check({"value": 360000, "chunk_id": "[PCAP:p2:0]", "quote": "360.000,00 euros"})
        == "verified"
    )


def test_an_explicit_status_overrides_what_the_nulls_say() -> None:
    """E15: found / not_required / not_found sent before the citation and the value."""

    def check(status: str, value: object, cid: str = CID, quote: str = "360.000,00 euros") -> str:
        raw = {"status": status, "chunk_id": cid, "quote": quote, "value": value}
        r = check_field("f", raw, CHUNKS)
        assert r.value is None or status == "found"
        return r.check

    assert check("found", 360000) == "verified"
    assert check("found", 1, quote="1.000.000 euros") == "bad_quote"
    assert check("found", None) == "not_found"  # found with nothing in it
    assert check("not_found", 360000) == "not_found"  # a value sent anyway is not used
    assert check("not_required", 360000) == "explicit_none"  # a waiver, its quote checked
    assert check("not_required", None, cid="", quote="") == "not_found"  # an uncited waiver
    assert check("not_required", None, quote="no se exige nada") == "bad_quote"


# a certification clause: each check cites the line that names its certification (26 Nov)
CERTS_TEXT = (
    "Se exigirán las certificaciones ISO 14001, ENS categoría MEDIA, ENS categoría ALTA, "
    "Esquema Nacional de Seguridad y ENS (RD 311/2022) categoría BÁSICA."
)
CERT_CHUNKS = {"PCAP:p3:0": Chunk("PCAP:p3:0", "PCAP", 3, CERTS_TEXT)}


def _cert_fields(*certs: str) -> dict[str, FieldResult]:
    raw = {
        "value": list(certs),
        "chunk_id": "PCAP:p3:0",
        "quote": "Se exigirán las certificaciones",
    }
    return {"certifications": check_field("certifications", raw, CERT_CHUNKS)}


def test_a_certification_the_company_lacks_is_a_plain_fail() -> None:
    fields = _cert_fields("ISO 14001")
    [req] = check_requirements(
        fields, load_profile(Path("data/company/profile.yaml")), None, CERT_CHUNKS
    )
    assert (req.verdict, req.name) == ("fail", "certification ISO 14001")
    assert req.citation is not None and "ISO 14001" in req.citation.quote


def _certs(*certs: str) -> dict[str, str]:
    profile = load_profile(Path("data/company/profile.yaml"))  # ENS medio
    return {
        r.name: r.verdict
        for r in check_requirements(_cert_fields(*certs), profile, None, CERT_CHUNKS)
    }


def test_ens_is_compared_by_category() -> None:
    assert _certs("ENS categoría MEDIA", "ENS categoría ALTA", "Esquema Nacional de Seguridad") == {
        "certification ENS categoría MEDIA": "pass",
        "certification ENS categoría ALTA": "fail",
        "certification Esquema Nacional de Seguridad": "open",  # no category named
    }
    # the RD's year is not taken for a certification number
    assert _certs("ENS (RD 311/2022) categoría BÁSICA") == {
        "certification ENS (RD 311/2022) categoría BÁSICA": "pass"
    }


def test_solvency_not_read_from_the_pliego_is_unestablished() -> None:
    from licita.decide.requirements import unestablished

    ok = {"value": 360000, "chunk_id": "PCAP:p2:0", "quote": "360.000,00 euros"}
    lie = {"value": 1, "chunk_id": "PCAP:p2:0", "quote": "1.000.000 euros"}
    fields = {
        "economic_solvency": check_field("economic_solvency", ok, CHUNKS),
        "technical_solvency": check_field("technical_solvency", lie, CHUNKS),
    }
    assert unestablished(fields) == ["technical_solvency (bad_quote)"]
    assert unestablished({}) == [
        "economic_solvency (missing)",
        "technical_solvency (missing)",
    ]


def _economic(
    head: FeedPage, any_of: bool, *criteria: dict[str, object], months: int | None = None
) -> tuple[str, str]:
    """Verdict and reason for the Policía tender (valor estimado €177,677.78)."""
    tender = next(t for t in head.tenders if "Opentext" in t.title)
    q = "volumen anual de negocios"
    fields = {
        "economic_solvency": check_field(
            "economic_solvency",
            {"value": {"any_of": any_of, "criteria": list(criteria)}, "chunk_id": CID, "quote": q},
            CHUNKS,
        )
    }
    if months is not None:
        raw = {"value": months, "chunk_id": CID, "quote": q}
        fields["max_duration_months"] = check_field("max_duration_months", raw, CHUNKS)
    [req] = check_requirements(fields, PROFILE, tender)
    return req.verdict, req.reason


def _c(
    kind: str, eur: float | None = None, x: float | None = None, base: str | None = None
) -> dict[str, object]:
    return {"kind": kind, "amount_eur": eur, "multiple": x, "base": base}


def test_solvency_as_real_pliegos_state_it(head: FeedPage) -> None:
    """Profile: turnover €1.4M, insurance €600k, net worth €420k."""
    # fixed amount
    assert _economic(head, False, _c("turnover", 90000))[0] == "pass"
    assert _economic(head, False, _c("turnover", 2_000_000))[0] == "fail"
    # relative to the contract, computed from the feed: 1 x valor estimado = €177,677.78
    verdict, reason = _economic(head, False, _c("turnover", x=1, base="estimated_value"))
    assert verdict == "pass" and "€177,678" in reason
    # 1.5 x the annual value: valor estimado over the duration with extensions (24 months)
    verdict, reason = _economic(head, False, _c("turnover", x=1.5, base="annual_value"), months=24)
    assert verdict == "pass" and "€133,258" in reason
    # ...and without that duration it cannot be computed: open, never a guess
    assert _economic(head, False, _c("turnover", x=1.5, base="annual_value"))[0] == "open"
    # other means: insurance and net worth against the profile
    assert _economic(head, False, _c("insurance", 75000))[0] == "pass"
    assert _economic(head, False, _c("insurance", 1_000_000))[0] == "fail"
    assert _economic(head, False, _c("net_worth"))[0] == "pass"  # "patrimonio neto positivo"
    assert _economic(head, False, _c("other"))[0] == "open"


def test_alternatives_and_cumulative_criteria(head: FeedPage) -> None:
    big = _c("turnover", 2_000_000)  # the company fails it
    # "o bien": one met is enough; failing all computable ones is a fail
    assert _economic(head, True, big, _c("insurance", 75000))[0] == "pass"
    assert _economic(head, True, big, _c("insurance", 1_000_000))[0] == "fail"
    assert _economic(head, True, big, _c("other"))[0] == "open"  # the other may be met
    # cumulative: one computable fail fails; anything open keeps a pass open
    assert _economic(head, False, big, _c("other"))[0] == "fail"
    assert _economic(head, False, _c("turnover", 90000), _c("other"))[0] == "open"


def _grouped(head: FeedPage, *requirements: list[dict[str, object]]) -> tuple[str, str]:
    """Verdict and reason for solvency as requirements, each with its alternatives (23 Nov)."""
    tender = next(t for t in head.tenders if "Opentext" in t.title)
    value = {"requirements": [{"alternatives": alts} for alts in requirements]}
    raw = {"value": value, "chunk_id": CID, "quote": "volumen anual de negocios"}
    fields = {"economic_solvency": check_field("economic_solvency", raw, CHUNKS)}
    [req] = check_requirements(fields, PROFILE, tender)
    return req.verdict, req.reason


def test_a_choice_of_means_plus_a_mandatory_one(head: FeedPage) -> None:
    """20957105: "alguno o algunos" of turnover and a bank report, and "de forma obligatoria" an
    insurance. The flat shape had to call it all-of or any-of; both were wrong."""
    big, bank = _c("turnover", 2_000_000), _c("other")  # the company fails the turnover
    # the choice is open (the bank report may be met), the insurance passes: open
    verdict, reason = _grouped(head, [big, bank], [_c("insurance", 600_000)])
    assert verdict == "open"
    assert reason.startswith("(turnover") and " OR " in reason and "; insurance" in reason
    # the mandatory insurance fails: the tender fails, whatever the choice
    assert _grouped(head, [big, bank], [_c("insurance", 1_000_000)])[0] == "fail"
    # a met alternative and a met mandatory means: pass
    assert _grouped(head, [_c("turnover", 90000), bank], [_c("insurance", 75000)])[0] == "pass"


def test_only_a_required_classification_is_a_requirement() -> None:
    def reqs(value: object) -> list[str]:
        raw = {"value": value, "chunk_id": CID, "quote": "volumen anual de negocios"}
        fields = {"classification": check_field("classification", raw, CHUNKS)}
        return [r.name for r in check_requirements(fields, PROFILE)]

    group = "Grupo L, Subgrupo 03, Categoría 2"
    # 20906490: offered "en sustitución de la solvencia", not asked for
    assert reqs({"status": "alternative", "value": group}) == []
    assert reqs({"status": "not_required", "value": None}) == []
    assert reqs({"status": "required", "value": group}) == ["classification"]
    assert reqs(group) == ["classification"]  # analyses saved before 23 Nov: a bare string


def test_a_bare_value_instead_of_an_object_is_uncited_not_a_crash() -> None:
    # 20913966, 22 Nov: the model sent "budget_eur": "88838.89" and the graph crashed
    r = check_field("budget_eur", "88838.89", CHUNKS)
    assert (r.value, r.check, r.citation) == ("88838.89", "uncited", None)
    assert check_field("certifications", [], CHUNKS).check == "not_found"


def test_a_shortened_chunk_id_resolves_only_when_one_chunk_holds_the_quote() -> None:
    from licita.documents.chunk import Chunk
    from licita.extract.citations import check_field

    ppt = Chunk("PPT:b8", "PPT", 4, "Presupuesto máximo de licitación: 110.050,00 euros.")
    pcap = Chunk("PCAP:b8", "PCAP", 9, "Garantía definitiva: 5 por ciento.")
    chunks = {ppt.id: ppt, pcap.id: pcap}
    raw = {"value": 110050, "chunk_id": "b8", "quote": "110.050,00 euros"}
    r = check_field("budget_eur", raw, chunks)
    assert r.check == "verified" and r.citation and r.citation.chunk_id == "PPT:b8"
    # the quote is in neither "b8": still unknown, never guessed
    raw["quote"] = "un texto que no está"
    assert check_field("budget_eur", raw, chunks).check == "unknown_chunk"
    # two chunks end in ":b8" and both hold the quote: ambiguous, so unknown
    twin = Chunk("ANEXO:b8", "ANEXO", 1, "Presupuesto máximo de licitación: 110.050,00 euros.")
    raw["quote"] = "110.050,00 euros"
    assert check_field("budget_eur", raw, chunks | {twin.id: twin}).check == "unknown_chunk"
