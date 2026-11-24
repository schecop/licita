from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from licita.cli import main
from licita.config import AppConfig, PlacspConfig, load_config
from tests.conftest import HEAD, PAGE2


def test_budget_reports_the_cap(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["budget"]) == 0
    assert "of $15" in capsys.readouterr().out


def _cfg(tmp: Path) -> AppConfig:
    base = load_config(Path("config/example.yaml"))
    placsp = PlacspConfig(
        feed_url="https://example.test/head.atom",
        cache_dir=tmp / "atom",
        db_path=tmp / "licita.db",
        throttle_seconds=1,
    )
    return base.model_copy(update={"placsp": placsp})


def _client() -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        name = str(request.url).rsplit("/", 1)[-1]
        body = {"head.atom": HEAD, PAGE2.name: PAGE2}[name].read_bytes()
        return httpx.Response(200, content=body)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_ingest_then_inbox_lists_the_candidates(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("licita.placsp.fetch.time.sleep", lambda s: None)
    cfg = _cfg(tmp_path)
    assert main(["ingest", "--today", "2026-11-15"], client=_client(), cfg=cfg) == 0
    out = capsys.readouterr().out
    assert "2 pages (2 downloaded, 0 cached)" in out
    assert "7 tenders in the store" in out

    assert main(["inbox", "--today", "2026-11-16", "--no-go"], cfg=cfg) == 0
    out = capsys.readouterr().out
    # 6 open: Policía (candidate), Seg. Social (budget), Cantabria (budget; its region is open
    # since 24 Nov), and 3 outside CPV: backup (72910000), works (45211000), Taibilla (page 2)
    assert "1 candidates of 6 open tenders" in out
    assert "Opentext" in out
    assert "no lot within" in out  # lots: the reason is about the lots, not the total
    assert "Cantabria (ES13) outside" not in out  # a region is never a no-go reason
    assert "+ 3 outside the profile's CPV codes" in out


def test_second_ingest_is_incremental(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("licita.placsp.fetch.time.sleep", lambda s: None)
    cfg = _cfg(tmp_path)
    main(["ingest", "--today", "2026-11-15"], client=_client(), cfg=cfg)
    capsys.readouterr()
    # next day: a new head file; the store already holds updates up to the 15th 19:49,
    # and the head reaches back past that, so page 2 is not needed
    assert main(["ingest", "--today", "2026-11-16"], client=_client(), cfg=cfg) == 0
    out = capsys.readouterr().out
    assert "1 pages (1 downloaded, 0 cached)" in out
    assert "0 new or updated" in out


def test_ingest_warns_when_the_page_cap_cuts_the_walk(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("licita.placsp.fetch.time.sleep", lambda s: None)
    cfg = _cfg(tmp_path)
    cfg = cfg.model_copy(update={"placsp": cfg.placsp.model_copy(update={"max_pages": 1})})
    main(["ingest", "--today", "2026-11-15"], client=_client(), cfg=cfg)
    assert "warning: stopped at max_pages=1" in capsys.readouterr().out


def test_ingest_during_maintenance_says_so_and_stores_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    waf = b"<html><title>Error</title><body>Web Application Firewall<P/></body></html>"
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=waf)))
    cfg = _cfg(tmp_path)
    assert main(["ingest", "--today", "2026-11-18"], client=client, cfg=cfg) == 1
    assert "may be down for maintenance" in capsys.readouterr().out
    assert not cfg.placsp.cache_dir.exists() or not any(cfg.placsp.cache_dir.iterdir())


def test_questions_lists_the_queue_and_what_is_known(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from licita.answers import open_question
    from licita.knowledge import KnowledgeStore

    cfg = _cfg(tmp_path)
    assert main(["questions"], cfg=cfg) == 0  # first run: taxonomy + onboarding seeded
    out = capsys.readouterr().out
    assert "no open questions" in out
    assert "3 facts known" in out and "tech.stack (incomplete)" in out
    ks = KnowledgeStore(cfg.placsp.db_path)
    open_question(ks, cfg.knowledge.company_id, "delivery.onsite", "20957352")
    open_question(ks, cfg.knowledge.company_id, "delivery.onsite", "20913966")
    ks.close()
    assert main(["questions"], cfg=cfg) == 0
    out = capsys.readouterr().out
    assert "#1 [open] delivery.onsite · 2 pliego(s)" in out
    assert "¿En qué provincias" in out
    assert "3 facts known" in out  # the seed was not loaded twice
