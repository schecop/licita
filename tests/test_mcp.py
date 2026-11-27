"""The MCP server, driven by a real MCP client in-process: the tools it announces, the cited
decision it hands over, its refusals, and the pliego search. No network, no model: the search
runs on the free hashing embedder, without reranker."""

from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pymupdf
import pytest
from mcp import Client

from licita.config import AnalysisConfig, AppConfig, PlacspConfig, load_config
from licita.mcp_server import Licita, build_server
from licita.retrieval.embed import HashingEmbedder

DISCARDED, CANDIDATE, QUESTION = "20958050", "20957352", "20957910"


def _analysis(n: str, **outcome: Any) -> dict[str, Any]:
    base = {
        "decision": "no_go",
        "status": "discarded",
        "route": "auto",
        "by": "model",
        "reason": "exige integración en la RNS del CCN-CERT",
        "confidence": 0.95,
        "citation": {"chunk": "PCAP:b2", "page": 8, "quote": "integrado en la Red Nacional de SOC"},
        "needs_info": [],
        "facts_used": [1],
        "pros": ["solvencia económica"],
        "cons": [
            {
                "reason": "no consta la integración en la RNS",
                "kind": "requisito_excluyente",
                "citation": {"chunk": "PCAP:b2", "page": 8, "quote": "integrado en la Red"},
                "fact_key": "finance.solvency",
                "proven": True,
            }
        ],
        "proven": True,
    }
    return {
        "entry_id": f"https://x/{n}",
        "title": f"Servicio {n}",
        "outcome": base | outcome,
        "events": [{"node": "screen", "rules": {"cpv": "pass", "region": "open"}}],
        "fields": {
            "budget_eur": {
                "value": 121686.73,
                "check": "verified",
                "citation": {"chunk": "PCAP:p5:1", "page": 5, "quote": "121.686,73 € + IVA"},
            },
            "classification": {"value": None, "check": "not_found", "citation": None},
            "duration_months": {"value": 99, "check": "bad_quote", "citation": None},
        },
        "requirements": [
            {
                "name": "economic_solvency",
                "verdict": "pass",
                "reason": "turnover",
                "citation": {"chunk": "PCAP:b2", "page": 7, "quote": "al menos 219.036,11 €"},
            },
            {  # the 26 Nov failure, as saved before the fix: another certification's clause
                "name": "certification ISO 45001",
                "verdict": "fail",
                "reason": "requires ISO 45001: not held",
                "citation": {
                    "chunk": "PCAP:b1",
                    "page": 5,
                    "quote": "Esquema Nacional de Seguridad",
                },
            },
            {
                "name": "certification ENS categoría MEDIA",
                "verdict": "pass",
                "reason": "company is ENS medio",
                "citation": {
                    "chunk": "PCAP:b1",
                    "page": 5,
                    "quote": "Esquema Nacional de Seguridad",
                },
            },
        ],
        "calls": [{"role": "decision", "usd": "0.0022"}, {"role": "extraction", "usd": "0.0084"}],
    }


@pytest.fixture
def lic(tmp_path: Path) -> Licita:
    base = load_config(Path("config/example.yaml"))
    cfg: AppConfig = base.model_copy(
        update={
            "placsp": PlacspConfig(db_path=tmp_path / "licita.db", cache_dir=tmp_path / "atom"),
            "analysis": AnalysisConfig(pliegos_dir=tmp_path / "pliegos"),
        }
    )
    analyses = tmp_path / "analyses"
    analyses.mkdir()
    rows = {
        DISCARDED: _analysis(DISCARDED),
        CANDIDATE: _analysis(CANDIDATE, decision="go", status="candidate", cons=[], proven=False),
        QUESTION: _analysis(
            QUESTION,
            decision=None,
            status="candidate",
            by="requirements",
            needs_info=[{"key": "staff.profiles"}],
            cons=[],
            proven=False,
        ),
    }
    for n, a in rows.items():
        (analyses / f"{n}.json").write_text(json.dumps(a, ensure_ascii=False), "utf-8")
    pdf = tmp_path / "pliegos" / DISCARDED
    pdf.mkdir(parents=True)
    doc = pymupdf.open()
    for text in (
        "CLÁUSULA 1. OBJETO\nServicio de centro de operaciones de seguridad 24x7.",
        "CLÁUSULA 9. CERTIFICACIONES\nEl adjudicatario acreditará la certificación ISO 27001 "
        "vigente y el Esquema Nacional de Seguridad en categoría alta.",
        "CLÁUSULA 14. PENALIDADES\nEl retraso en la resolución de incidencias críticas se "
        "penalizará con el 1% del precio mensual por hora.",
    ):
        doc.new_page().insert_text((72, 72), text, fontsize=11)
    doc.save(pdf / "PPT.pdf")
    doc.close()
    return Licita(
        cfg,
        analyses=analyses,
        embedder=HashingEmbedder(),
        rerank=False,
        ledger=tmp_path / "cost.jsonl",
    )


def call(lic: Licita, tool: str, args: dict[str, Any]) -> tuple[bool, Any]:
    """(is_error, structured result or error text) through a real client session."""

    async def go() -> tuple[bool, Any]:
        async with Client(build_server(lic)) as c:
            r = await c.call_tool(tool, args)
            text = r.content[0].text if r.content else ""  # type: ignore[union-attr]
            return bool(r.is_error), text if r.is_error else (
                r.structured_content or json.loads(text)
            )

    return asyncio.run(go())


def test_it_announces_three_read_only_tools(lic: Licita) -> None:
    async def go() -> list[Any]:
        async with Client(build_server(lic)) as c:
            return list((await c.list_tools()).tools)

    tools = asyncio.run(go())
    assert {t.name for t in tools} == {"list_tenders", "get_tender", "search_pliego"}
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)
    assert all(len(t.description or "") > 150 for t in tools)  # the model picks by these


def test_list_tenders_gives_the_three_outcomes_and_filters_by_one(lic: Licita) -> None:
    err, out = call(lic, "list_tenders", {})
    assert not err
    assert out["by_outcome"] == {"discarded": 1, "candidate": 1, "question": 1}
    by = {r["tender"]: r for r in out["tenders"]}
    assert by[QUESTION]["needs_from_company"] == ["staff.profiles"]
    assert by[DISCARDED]["budget_eur"] == 121686.73
    assert "prueba comprobada por código" in by[DISCARDED]["basis"]
    assert "sin prueba" in by[CANDIDATE]["basis"]  # a model go: its judgement, said as such

    err, only = call(lic, "list_tenders", {"outcome": "candidate"})
    assert [r["tender"] for r in only["tenders"]] == [CANDIDATE]


def test_get_tender_hands_over_every_citation_as_document_page_quote(lic: Licita) -> None:
    err, out = call(lic, "get_tender", {"tender": DISCARDED})
    assert not err
    d = out["decision"]
    assert d["verdict"] == "no_go" and "comprobada por código" in d["basis"]
    assert d["citation"] == {
        "document": "PCAP",
        "page": 8,
        "quote": "integrado en la Red Nacional de SOC",
    }
    against = d["against"][0]
    assert "comprobado por código" in against["basis"]
    assert against["company_fact"] == "finance.solvency"
    assert against["citation"]["document"] == "PCAP"
    assert out["fields"]["budget_eur"]["citation"]["page"] == 5
    req = {r["requirement"]: r for r in out["requirements"]}
    assert req["economic solvency"]["result"] == "cumple"
    assert req["economic solvency"]["citation"]["quote"] == "al menos 219.036,11 €"
    assert out["notice_rules"] == {"cpv": "cumple", "region": "no se puede saber por el anuncio"}
    assert "finance.solvency" in out["company_facts_used"]  # the fact the proof contradicts
    assert out["pliegos"] == ["PPT.pdf"]


def test_a_citation_that_does_not_name_its_certification_is_never_served(lic: Licita) -> None:
    # saved as before the 26 Nov fix: ISO 45001 "cited" with the ENS clause
    _, out = call(lic, "get_tender", {"tender": DISCARDED})
    req = {r["requirement"]: r for r in out["requirements"]}
    assert req["ISO 45001"]["citation"] == "sin cláusula verificada"
    assert req["ISO 45001"]["result"] == "por valorar"  # never "no cumple" without its clause
    assert req["ENS categoría MEDIA"]["citation"]["quote"] == "Esquema Nacional de Seguridad"


def test_a_field_whose_quote_did_not_check_is_not_served_as_a_value(lic: Licita) -> None:
    _, out = call(lic, "get_tender", {"tender": DISCARDED})
    assert out["fields"]["duration_months"] == {
        "value": None,
        "citation": "no encontrado en los pliegos",
    }  # 99 was read, but its quote was not in the pliego
    assert out["fields"]["classification"]["value"] is None


def test_the_consumer_sees_no_internals_and_the_operator_does(lic: Licita) -> None:
    err, out = call(lic, "get_tender", {"tender": DISCARDED})
    assert not err
    text = json.dumps(out, ensure_ascii=False)
    for internal in ('"chunk"', "PCAP:b2", '"check"', "decided_by", "usd", '"debug"', "proven"):
        assert internal not in text, internal
    lic.debug = True
    _, dbg = call(lic, "get_tender", {"tender": DISCARDED})
    assert dbg["debug"]["decided_by"] == "model" and dbg["debug"]["citations_dropped"] == 1
    assert dbg["debug"]["analysis_cost_usd"] == pytest.approx(0.0106)
    assert dbg["debug"]["field_checks"]["duration_months"] == "bad_quote"


def test_a_wrong_tender_or_company_is_an_error_the_model_can_correct(lic: Licita) -> None:
    err, text = call(lic, "get_tender", {"tender": "999"})
    assert err and DISCARDED in text  # lists what exists
    err, text = call(lic, "list_tenders", {"company_id": "otra-empresa"})
    assert err and "next step" in text
    err, text = call(lic, "search_pliego", {"tender": CANDIDATE, "query": "ISO"})
    assert err and "no pliegos" in text


def test_search_pliego_returns_passages_with_document_and_page(lic: Licita) -> None:
    err, out = call(
        lic, "search_pliego", {"tender": DISCARDED, "query": "certificación ISO 27001", "k": 2}
    )
    assert not err
    top = out["passages"][0]
    assert top["document"] == "PPT" and top["pages"] == [2]
    assert "ISO 27001" in top["text"] and "debug" not in out
    assert not lic.ledger.exists()  # the hashing embedder is free: nothing on the ledger
    lic.debug = True
    err, dbg = call(lic, "search_pliego", {"tender": DISCARDED, "query": "ISO 27001", "k": 2})
    assert "bm25" in dbg["debug"]["found_by"][0] and dbg["debug"]["cost_usd"] == 0


def test_search_is_refused_past_the_budget_cap(lic: Licita) -> None:
    lic.ledger.write_text(json.dumps({"run": "x", "usd": str(Decimal("15"))}) + "\n", "utf-8")
    err, text = call(lic, "search_pliego", {"tender": DISCARDED, "query": "penalidades"})
    assert err and "budget" in text
