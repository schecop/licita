"""The API the front reads: inbox, cited detail, SSE progress (replay), review, questions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from licita.api import create_app
from licita.config import AppConfig, PlacspConfig, load_config

ANALYSIS = {
    "entry_id": "https://x/20957352",
    "title": "Asistencia informática",
    "outcome": {
        "decision": "no_go",
        "route": "review",
        "by": "model",
        "reason": "soporte presencial en Alicante",
        "confidence": 0.8,
        "citation": {"chunk": "PCAP:p2:0", "page": 2, "quote": "personarse en media hora"},
        "needs_info": [],
        "facts_used": [1],
    },
    "events": [{"node": "screen", "rules": {"cpv": "pass"}}, {"node": "decide"}],
    "fields": {
        "budget_eur": {
            "value": 23186.9,
            "check": "verified",
            "citation": {"chunk": "PCAP:p3:0", "page": 3, "quote": "la cuantía de 23.186,90 €"},
        }
    },
    "requirements": [],
}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.delenv("LICITA_LIVE", raising=False)
    analyses = tmp_path / "analyses"
    analyses.mkdir()
    (analyses / "20957352.json").write_text(json.dumps(ANALYSIS), "utf-8")
    base = load_config(Path("config/example.yaml"))
    cfg: AppConfig = base.model_copy(
        update={"placsp": PlacspConfig(db_path=tmp_path / "licita.db", cache_dir=tmp_path / "atom")}
    )
    return TestClient(create_app(cfg, analyses=analyses, reviews=tmp_path / "reviews"))


def test_the_inbox_lists_each_analysed_tender_with_its_decision(client: TestClient) -> None:
    [row] = client.get("/api/tenders").json()
    assert (row["number"], row["decision"], row["route"], row["confidence"]) == (
        "20957352",
        "no_go",
        "review",
        0.8,
    )
    assert row["reviewed"] is False


def test_the_detail_carries_every_citation(client: TestClient) -> None:
    d = client.get("/api/tenders/20957352").json()
    assert d["outcome"]["citation"]["quote"] == "personarse en media hora"
    assert d["fields"]["budget_eur"]["citation"]["page"] == 3
    assert client.get("/api/tenders/1").status_code == 404


def test_progress_replays_the_saved_graph_as_server_sent_events(client: TestClient) -> None:
    with client.stream("GET", "/api/tenders/20957352/progress?pace=0") as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    events = [line.split(": ", 1)[1] for line in body.splitlines() if line.startswith("event: ")]
    assert events == ["start", "node", "node", "done"]
    assert '"mode": "replay"' in body and '"decision": "no_go"' in body


def test_a_review_decision_is_kept_as_a_label(client: TestClient, tmp_path: Path) -> None:
    r = client.post(
        "/api/tenders/20957352/review",
        json={"decision": "no_go", "reason": "presencial en Alicante", "reviewed_by": "pablo"},
    )
    assert r.status_code == 200
    saved = yaml.safe_load((tmp_path / "reviews" / "20957352.yaml").read_text("utf-8"))
    assert saved["decision"] == "no_go" and saved["model"]["confidence"] == 0.8
    assert client.get("/api/tenders").json()[0]["reviewed"] is True
    assert (
        client.post(
            "/api/tenders/20957352/review", json={"decision": "maybe", "reason": "x"}
        ).status_code
        == 422
    )


def test_answering_a_question_from_the_web_needs_live_mode(client: TestClient) -> None:
    r = client.post("/api/questions/1/answer", json={"text": "Solo en Barcelona."})
    assert r.status_code == 403
    q = client.get("/api/questions").json()
    assert q["live"] is False and q["questions"] == []
