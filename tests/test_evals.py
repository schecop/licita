from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
import yaml

from licita.config import AppConfig
from licita.evals.labels import FieldLabel, Label, Where, load_labels
from licita.evals.score import (
    TenderScore,
    pick_threshold,
    report,
    score_tender,
    threshold_curve,
    value_correct,
    wilson_lower,
)
from licita.graph import analyse, record
from licita.llm.scripted import ScriptedLLM
from licita.placsp.feed import Tender
from tests.test_graph import GOOD, N, _deps, cfg, decider, extractor, policia, with_pliego

__all__ = ["cfg", "policia", "with_pliego"]  # fixtures shared with the graph tests


def _gold(value: Any, page: int | None = 2, waived: bool = False) -> FieldLabel:
    where: Where | str = (
        "absent" if page is None else Where(doc="PCAP", page=page, quote="x", waived=waived)
    )
    return FieldLabel(value=value, where=where, checked="confirmed")


def _solv(*criteria: dict[str, Any], any_of: bool = False) -> dict[str, Any]:
    return {"any_of": any_of, "criteria": list(criteria)}


def _c(
    kind: str, eur: float | None = None, x: float | None = None, base: str | None = None
) -> dict[str, Any]:
    return {"kind": kind, "amount_eur": eur, "multiple": x, "base": base}


def test_value_rules_per_field() -> None:
    v = value_correct
    # amounts: within 0.5 %
    assert v("budget_eur", _gold(240000), 240900, "verified")
    assert not v("budget_eur", _gold(240000), 264000, "verified")
    assert not v(
        "budget_eur", _gold(240000), 240000, "bad_quote"
    )  # an unverified value counts wrong
    # solvency: criteria matched one to one, by amount or by multiple and base
    gold = _gold(_solv(_c("turnover", x=1.5, base="annual_value")))
    assert v(
        "economic_solvency", gold, _solv(_c("turnover", 229079, 1.5, "annual_value")), "verified"
    )
    assert not v(
        "economic_solvency", gold, _solv(_c("insurance", x=1.5, base="annual_value")), "verified"
    )
    alternatives = _gold(_solv(_c("turnover", 90000), _c("insurance", 75000), any_of=True))
    pred = _solv(_c("insurance", 75000), _c("turnover", 90000), any_of=True)
    assert v("economic_solvency", alternatives, pred, "verified")  # order does not matter
    assert not v("economic_solvency", alternatives, {**pred, "any_of": False}, "verified")
    # requirements with alternatives: the old flat shape reads the same
    req = _gold(
        {"requirements": [{"alternatives": [_c("turnover", 90000), _c("insurance", 75000)]}]}
    )
    assert v("economic_solvency", req, pred, "verified")
    grouped = _gold(
        {
            "requirements": [
                {"alternatives": [_c("turnover", 837000, 1.5, "annual_value"), _c("other")]},
                {"alternatives": [_c("insurance", 600000, 1, "estimated_value")]},
            ]
        }
    )
    pred_grouped = {
        "requirements": [
            {"alternatives": [_c("insurance", x=1, base="estimated_value")]},  # the formula
            {"alternatives": [_c("other"), _c("turnover", 837000)]},
        ]
    }
    assert v("economic_solvency", grouped, pred_grouped, "verified")
    # all three as alternatives of one requirement is not the same thing
    flat = _solv(_c("turnover", 837000), _c("other"), _c("insurance", 600000), any_of=True)
    assert not v("economic_solvency", grouped, flat, "verified")
    # certifications: by number, ENS by category
    gold_certs = _gold(["ISO/IEC 27001", "ENS categoría MEDIA"])
    assert v(
        "certifications",
        gold_certs,
        ["ISO 27001 en vigor", "Esquema Nacional de Seguridad, media"],
        "verified",
    )
    assert not v("certifications", gold_certs, ["ISO 27001"], "verified")
    # a name without a number: what the model adds in brackets does not count (20958054)
    fiware = _gold(["FIWARE-Ready"])
    assert v(
        "certifications", fiware, ["FIWARE-Ready (otorgada por la FIWARE Foundation)"], "verified"
    )
    # ...nor a leading "certificado de" (20967453)
    assert v(
        "certifications", _gold(["Certificado de partner de IBM"]), ["Partner de IBM"], "verified"
    )
    # a means listed twice is one means (20957685: the same turnover as two alternatives)
    turnover = _c("turnover", x=1, base="estimated_value")
    once = _gold({"requirements": [{"alternatives": [turnover]}]})
    twice = {"requirements": [{"alternatives": [turnover, turnover]}, {"alternatives": [turnover]}]}
    assert v("economic_solvency", once, twice, "verified")
    # classification: required or not; one offered instead of solvency is not required
    alt = {"status": "alternative", "value": "Grupo L, Subgrupo 03, Categoría 2"}
    assert v("classification", _gold(None, waived=True), alt, "verified")
    assert v("classification", _gold(alt), {"status": "not_required", "value": None}, "verified")
    assert not v("classification", _gold(alt), {**alt, "status": "required"}, "verified")
    required = _gold({"status": "required", "value": "Grupo V"})
    assert v("classification", required, "Grupo V subgrupo 2", "verified")
    assert not v("classification", required, None, "not_found")
    # absent or waived: right unless the model reports a cited requirement
    assert v("classification", _gold(None, page=None), None, "not_found")
    assert v("classification", _gold(None, waived=True), None, "explicit_none")
    assert not v("classification", _gold(None, page=None), "Grupo V subgrupo 2", "verified")
    assert v("economic_solvency", _gold(None, waived=True), _solv(), "verified")


def test_a_done_label_must_be_complete(tmp_path: Path) -> None:
    base: dict[str, Any] = {
        "entry_id": "…/1",
        "title": "t",
        "split": "dev",
        "status": "done",
        "fields": {"budget_eur": {"value": 1, "where": "absent", "checked": None}},
    }
    with pytest.raises(ValueError, match="decision"):
        Label.model_validate(base)
    (tmp_path / "1.yaml").write_text(yaml.safe_dump(base | {"status": "draft"}), "utf-8")
    assert load_labels(tmp_path) == []  # drafts are not scored
    assert len(load_labels(tmp_path, drafts=True)) == 1


def _score(
    gold: str,
    decision: str | None,
    conf: float | None,
    by: str = "model",
    cited: bool = True,
    needs_info: bool = False,
) -> TenderScore:
    return TenderScore("1", "dev", gold, decision, "auto", by, conf, cited, [], [], needs_info)


def test_the_threshold_is_the_lowest_that_discards_no_labelled_go() -> None:
    """24 Nov: nobody reviews. A discarded go fails the system, so the threshold is the lowest
    confidence at which a model no-go discards without losing a labelled go."""
    scores = [
        _score("no_go", "no_go", 0.95),
        _score("no_go", "no_go", 0.8),
        _score("go", "no_go", 0.6),  # Calp: a go the model doubted, must stay a candidate
        _score("go", "go", 0.7),  # a go is a candidate at any confidence
        _score("no_go", "no_go", 0.99, cited=False),  # uncited: never discarded
        _score("no_go", "no_go", 1.0, by="requirements"),  # by code: always discarded
        _score("go", None, 0.6, needs_info=True),  # a question to the company: pending
    ]
    curve = threshold_curve(scores)
    at = {p.threshold: p for p in curve}
    assert at[0.6].lost_go == 1 and not at[0.6].passes_gate
    assert pick_threshold(curve) == 0.7
    p = at[0.7]
    assert (p.lost_go, p.discarded, p.candidates, p.pending) == (0, 3, 3, 1)
    assert p.false_candidates == 1  # the uncited no-go: noise the company reads
    assert p.correct == 5 and p.accuracy == pytest.approx(5 / 7)
    assert at[0.9].discarded == 2  # the 0.8 no-go is a candidate now: gate holds, more noise
    assert wilson_lower(3, 3) < 0.5  # three out of three is not proof of 95 %


def test_what_the_company_sees() -> None:
    from licita.decide.decision import client_status

    assert client_status("no_go", "rules", 1.0, True, False, 0.7) == "discarded"
    assert client_status("no_go", "model", 0.7, True, False, 0.7) == "discarded"
    assert client_status("no_go", "model", 0.69, True, False, 0.7) == "candidate"
    assert client_status("no_go", "model", 0.95, False, False, 0.7) == "candidate"  # uncited
    assert client_status("go", "model", 0.2, True, False, 0.7) == "candidate"
    assert client_status(None, "requirements", None, False, False, 0.7) == "candidate"
    assert client_status(None, "model", 0.5, True, True, 0.7) == "needs_info"


@pytest.mark.usefixtures("with_pliego")
def test_a_perfect_run_scores_perfectly_and_finds_every_labelled_quote(
    cfg: AppConfig, policia: Tender
) -> None:
    """End to end: the graph on the synthetic pliego, its saved record, a label written from the
    pliego, and the score."""
    dec = ScriptedLLM([decider("go", 0.95, "No se exige clasificación empresarial.")])
    a = asyncio.run(analyse(_deps(cfg, ScriptedLLM([extractor(GOOD)] * N), dec), policia))
    fields = {}
    for name in ("budget_eur", "economic_solvency", "technical_solvency", "required_staff"):
        value, quote = GOOD[name]
        page = next(c.page for c in a.state["chunks"].values() if quote and quote in c.text)
        fields[name] = FieldLabel(
            value=value, where=Where(doc="PCAP", page=page, quote=quote), checked="confirmed"
        )
    fields["classification"] = FieldLabel(
        value=None,
        where=Where(doc="PCAP", page=2, quote="No se exige clasificación", waived=True),
        checked="confirmed",
    )
    label = Label(
        entry_id=policia.entry_id,
        title=policia.title,
        split="dev",
        status="done",
        labelled_by="test",
        labelled_on="2026-11-20",
        decision="go",
        deciding_clause=Where(doc="PCAP", page=2, quote="No se exige clasificación"),
        fields=fields,
    )
    s = score_tender(label, record(a), a.state["chunks"])
    assert s.decision_correct and s.unlocatable == []
    assert all(f.correct for f in s.fields), [f for f in s.fields if not f.correct]
    assert all(f.retrieved for f in s.fields if f.retrieved is not None)
    assert report([s]).summary()["decision_accuracy"] == 1.0


def test_each_wrong_field_gets_the_cause_that_decides_its_fix() -> None:
    from licita.documents.chunk import Chunk
    from licita.evals.score import miss_cause

    assert miss_cause(_gold(100), retrieved=False) == "retrieval"
    assert miss_cause(_gold(100), retrieved=True) == "reading"
    assert miss_cause(_gold(None, page=None), retrieved=None) == "invented"
    assert miss_cause(_gold(100), retrieved=None) == "unlocatable"

    chunk = Chunk("PCAP:p2:0", "PCAP", 2, "El presupuesto es x euros.")
    label = Label(
        entry_id="https://x/1",
        title="t",
        split="dev",
        status="draft",
        decision="no_go",
        fields={"budget_eur": _gold(100)},
    )
    outcome = {"decision": "no_go", "route": "auto", "by": "rules", "confidence": 1.0}
    stopped = {"outcome": outcome, "hits": {}, "fields": {}}  # a feed rule ended the run
    s = score_tender(label, stopped, {chunk.id: chunk})
    assert s.fields[0].cause == "not_extracted"
    assert report([s]).field_table() == {}  # left out of the field accuracies
    shown = {
        "outcome": outcome,
        "hits": {"economics": [{"chunk": "PCAP:p2:0"}]},
        "fields": {"budget_eur": {"value": 90, "check": "ok", "citation": None}},
    }
    assert score_tender(label, shown, {chunk.id: chunk}).fields[0].cause == "reading"
