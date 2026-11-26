"""The API the web reads: the portal, the cited detail, the company's actions on a tender, the
search job over SSE (resumable), the pliegos, and the company profile. No network, no model."""

from __future__ import annotations

import json
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from licita.api import create_app
from licita.config import AppConfig, PlacspConfig, load_config
from licita.jobs import FeedResult
from licita.placsp.feed import Tender
from licita.store import Store

N = "20957352"
ANALYSIS = {
    "entry_id": f"https://x/{N}",
    "title": "Asistencia informática",
    "outcome": {
        "decision": "no_go",
        "status": "candidate",
        "route": "review",
        "by": "model",
        "reason": "soporte presencial en Alicante",
        "confidence": 0.8,
        "citation": {"chunk": "PCAP:p2:0", "page": 2, "quote": "personarse en media hora"},
        "needs_info": [],
        "facts_used": [1],
        "pros": ["solvencia económica"],
        "cons": [{"reason": "presencia", "kind": "juicio", "proven": False}],
    },
    "events": [
        {"node": "screen", "rules": {"cpv": "pass"}},
        {"node": "decide", "outcome": {"status": "candidate"}},
    ],
    "fields": {
        "budget_eur": {
            "value": 23186.9,
            "check": "verified",
            "citation": {"chunk": "PCAP:p3:0", "page": 3, "quote": "la cuantía de 23.186,90 €"},
        },
        "contract_object": {
            "value": "soporte informático presencial",
            "check": "verified",
            "citation": None,
        },
    },
    "requirements": [],
    "calls": [
        {"role": "decision", "model": "m", "input_tokens": 10, "output_tokens": 2, "usd": "0.004"}
    ],
}


def _tender(today: datetime) -> Tender:
    return Tender(
        entry_id=f"https://x/{N}",
        folder_id="F1",
        updated=today,
        status="PUB",
        title="Asistencia informática",
        contract_type="2",
        buyer="Ayuntamiento",
        url=None,
        budget_eur=Decimal("23186.90"),
        cpvs=["72250000"],
        nuts="ES51",
        deadline=today + timedelta(days=20),
        lots=[],
        documents=[],
        award_criteria=[],
    )


@pytest.fixture
def cfg(tmp_path: Path) -> AppConfig:
    base = load_config(Path("config/example.yaml"))
    return base.model_copy(
        update={"placsp": PlacspConfig(db_path=tmp_path / "licita.db", cache_dir=tmp_path / "atom")}
    )


@pytest.fixture
def client(tmp_path: Path, cfg: AppConfig, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.delenv("LICITA_LIVE", raising=False)
    monkeypatch.delenv("LICITA_TODAY", raising=False)
    analyses = tmp_path / "analyses"
    analyses.mkdir()
    (analyses / f"{N}.json").write_text(json.dumps(ANALYSIS), "utf-8")
    pliegos = tmp_path / "pliegos" / N
    pliegos.mkdir(parents=True)
    (pliegos / "PCAP.pdf").write_bytes(b"%PDF-1.4 fake")
    store = Store(cfg.placsp.db_path)
    store.upsert([_tender(datetime.now(UTC))])
    store.close()

    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<!doctype html><title>Licita</title>", "utf-8")
    (web / "assets" / "app.js").write_text("console.log(1)", "utf-8")

    def no_network(c: AppConfig, today: Any) -> FeedResult:
        return FeedResult(pages=1, downloaded=0, cached=1, changed=0)

    app = create_app(
        cfg,
        analyses=analyses,
        pliegos=tmp_path / "pliegos",
        jobs_root=tmp_path / "jobs",
        ingest=no_network,
        pace=0,
        web=web,
    )
    # one event loop for the whole test, as a server has: the search job outlives its request
    with TestClient(app) as c:
        yield c


def test_the_portal_lists_each_tender_with_its_outcome_and_the_company_stage(
    client: TestClient,
) -> None:
    [row] = client.get("/api/tenders").json()
    assert (row["number"], row["status"], row["stage"], row["cons"], row["proven"]) == (
        N,
        "candidate",
        "nueva",
        1,
        False,
    )
    assert row["buyer"] == "Ayuntamiento" and row["cost_usd"] == 0.004


def test_the_detail_carries_every_citation_and_the_pliegos(client: TestClient) -> None:
    d = client.get(f"/api/tenders/{N}").json()
    assert d["outcome"]["citation"]["quote"] == "personarse en media hora"
    assert d["fields"]["budget_eur"]["citation"]["page"] == 3
    assert d["documents"] == [{"name": "PCAP.pdf", "doc": "PCAP", "bytes": 13}]
    assert client.get("/api/tenders/1").status_code == 404


def test_only_a_listed_pliego_is_served(client: TestClient) -> None:
    r = client.get(f"/api/tenders/{N}/documents/PCAP.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert client.get(f"/api/tenders/{N}/documents/..%2F..%2Flicita.db").status_code == 404
    assert client.get(f"/api/tenders/{N}/documents/PPT.pdf").status_code == 404


def test_stage_trash_and_restore(client: TestClient) -> None:
    r = client.patch(f"/api/tenders/{N}/state", json={"stage": "preparando", "notes": "ok"})
    assert r.json()["stage"] == "preparando"
    assert client.patch(f"/api/tenders/{N}/state", json={"stage": "x"}).status_code == 422
    client.patch(f"/api/tenders/{N}/state", json={"trashed": True})
    assert client.get("/api/tenders").json() == []
    [t] = client.get("/api/trash").json()
    assert t["expires_at"] is not None and t["discard"] is None
    client.patch(f"/api/tenders/{N}/state", json={"trashed": False})
    assert client.get("/api/tenders").json()[0]["stage"] == "preparando"
    history = client.get(f"/api/tenders/{N}").json()["history"]
    assert [h["kind"] for h in history] == ["stage", "notes", "trash", "restore"]


def test_discard_feedback_becomes_a_suggestion_the_company_accepts(client: TestClient) -> None:
    r = client.post(
        f"/api/tenders/{N}/feedback", json={"reason": "actividad", "text": "no hacemos presencial"}
    )
    s = r.json()["suggestion"]
    assert (
        s["key"] == "services.lines"
        and "soporte informático presencial" in s["value"]["not_offered"]
    )
    [trashed] = client.get("/api/trash").json()
    assert trashed["discard"] == {"reason": "actividad", "text": "no hacemos presencial"}
    company = client.get("/api/company").json()
    assert [x["id"] for x in company["suggestions"]] == [s["id"]]
    before = next(k for k in company["keys"] if k["key"] == "services.lines")["fact"]
    assert "not_offered" not in before["value"]

    client.post(f"/api/company/suggestions/{s['id']}", json={"accept": True})
    company = client.get("/api/company").json()
    fact = next(k for k in company["keys"] if k["key"] == "services.lines")["fact"]
    assert fact["source"] == "correction" and fact["origin_tender"] == N
    assert company["suggestions"] == []
    assert (
        client.post(f"/api/company/suggestions/{s['id']}", json={"accept": True}).status_code == 409
    )
    assert client.post(f"/api/tenders/{N}/feedback", json={"reason": "x"}).status_code == 422


def test_the_company_edits_a_fact_checked_against_its_schema(client: TestClient) -> None:
    ok = client.put(
        "/api/company/facts/commercial.terms",
        json={"value": {"min_hourly_rate_eur": 45, "min_contract_eur": 20000}},
    )
    assert ok.json()["status"] == "complete"
    bad = client.put(
        "/api/company/facts/commercial.terms", json={"value": {"min_contract_eur": "mucho"}}
    )
    assert bad.status_code == 422
    assert client.put("/api/company/facts/nope", json={"value": {}}).status_code == 404


def _events(body: str) -> list[dict[str, Any]]:
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


def test_the_search_job_runs_in_the_background_and_its_log_resumes(client: TestClient) -> None:
    job = client.post("/api/search").json()
    for _ in range(100):
        if client.get("/api/jobs").json()["active"] is None:
            break
        time.sleep(0.02)
    with client.stream("GET", f"/api/jobs/{job['id']}/events") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        events = _events("".join(r.iter_text()))
    kinds = [e["type"] for e in events]
    assert "error" not in kinds, events[-1]["message"]
    assert kinds[0] == "start" and kinds[-1] == "done"
    assert "tender_done" in kinds and events[-1]["analysed"] == [N]
    done = next(e for e in events if e["type"] == "tender_done")
    assert (done["decision"], done["decided_by"], done["proven"]) == ("no_go", "model", False)
    assert any("1 pasan todas las reglas" in e["message"] for e in events)
    assert not any("para ti" in e["message"] or "tu " in e["message"] for e in events)

    # a client that comes back reads only what it missed
    with client.stream("GET", f"/api/jobs/{job['id']}/events", headers={"Last-Event-ID": "3"}) as r:
        resumed = _events("".join(r.iter_text()))
    assert [e["seq"] for e in resumed] == [e["seq"] for e in events if e["seq"] > 3]
    assert client.get("/api/jobs/nope/events").status_code == 404


def test_progress_replays_the_saved_graph_as_server_sent_events(client: TestClient) -> None:
    with client.stream("GET", f"/api/tenders/{N}/progress?pace=0") as r:
        body = "".join(r.iter_text())
    events = [line.split(": ", 1)[1] for line in body.splitlines() if line.startswith("event: ")]
    assert events == ["start", "node", "node", "done"]


def test_answering_a_question_from_the_web_needs_live_mode(client: TestClient) -> None:
    r = client.post("/api/questions/1/answer", json={"text": "Solo en Barcelona."})
    assert r.status_code == 403
    q = client.get("/api/questions").json()
    assert q["live"] is False and q["questions"] == []


def test_the_front_is_served_as_a_single_page_app(client: TestClient) -> None:
    assert "<title>Licita" in client.get("/a/t/123").text
    assert client.get("/assets/app.js").text == "console.log(1)"
    assert client.get("/api/nope").status_code == 404
    assert "<title>Licita" in client.get("/..%2F..%2Flicita.db").text


def test_only_questions_a_current_analysis_waits_on_are_listed(
    client: TestClient, cfg: AppConfig, tmp_path: Path
) -> None:
    from licita.answers import load_taxonomy, open_question
    from licita.knowledge import KnowledgeStore

    ks = KnowledgeStore(cfg.placsp.db_path)
    load_taxonomy(ks, Path("data/company/taxonomy.yaml"))
    stale = open_question(ks, cfg.knowledge.company_id, "tech.stack", N)  # N asks for nothing now
    waiting: dict[str, Any] = json.loads(json.dumps(ANALYSIS))
    waiting["outcome"]["needs_info"] = [{"key": "delivery.onsite", "why": "x"}]
    (tmp_path / "analyses" / "20999999.json").write_text(json.dumps(waiting), "utf-8")
    live = open_question(ks, cfg.knowledge.company_id, "delivery.onsite", "20999999")
    ks.close()
    listed = client.get("/api/questions").json()["questions"]
    assert [q["id"] for q in listed] == [live] and stale != live
    assert listed[0]["tenders"] == ["20999999"] and listed[0]["known"] is False
    assert [q["id"] for q in client.get("/api/company").json()["questions"]] == [live]
