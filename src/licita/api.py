"""The HTTP API the front reads (FastAPI): inbox, cited detail, graph progress over SSE, the
company questions and the review inbox.

    uv run uvicorn licita.api:app --reload

Public by design, so nothing paid happens from the web unless the operator says so:
- progress over SSE replays the saved analysis by default (`runs/analyses/<n>.json`), at a pace
  that shows the graph working; a live run needs LICITA_LIVE=1 on the server;
- answering a company question calls a model (a cheap one), so it needs LICITA_LIVE=1 too;
- a review decision is stored as a label (data/labels/reviews/), never sent anywhere.
The front's build (web/dist) is served at / when present.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import yaml
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from licita.config import AppConfig, load_config
from licita.knowledge import KnowledgeStore
from licita.store import Store

ANALYSES = Path("runs/analyses")
REVIEWS = Path("data/labels/reviews")
WEB = Path("web/dist")


def live() -> bool:
    return os.environ.get("LICITA_LIVE") == "1"


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


class ReviewIn(BaseModel):
    decision: Literal["go", "no_go"]
    reason: str = Field(min_length=3, max_length=2000)
    reviewed_by: str = Field(default="web", max_length=80)


class AnswerIn(BaseModel):
    text: str = Field(min_length=2, max_length=4000)


def create_app(
    cfg: AppConfig | None = None, analyses: Path = ANALYSES, reviews: Path = REVIEWS
) -> FastAPI:
    cfg = cfg or load_config()
    app = FastAPI(title="Licita", version="0.1.0")

    def _analysis(n: str) -> dict[str, Any]:
        p = analyses / f"{n}.json"
        if not p.exists():
            raise HTTPException(404, f"no analysis for {n}")
        data: dict[str, Any] = json.loads(p.read_text("utf-8"))
        return data

    # feed data per tender, kept for the life of the process: a lookup by number scans the
    # table (~150 ms), once per inbox row made the inbox take 3 s
    feed: dict[str, dict[str, Any]] = {}

    def _tender(n: str) -> dict[str, Any]:
        if n in feed:
            return feed[n]
        store = Store(cfg.placsp.db_path)
        try:
            t = store.get(n)
        finally:
            store.close()
        feed[n] = (
            {}
            if t is None
            else {
                "buyer": t.buyer,
                "url": t.url,
                "budget_eur": t.budget_eur,
                "estimated_value_eur": t.estimated_value_eur,
                "deadline": t.deadline,
                "cpvs": t.cpvs,
            }
        )
        return feed[n]

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "live": live()}

    @app.get("/api/tenders")
    def tenders() -> list[dict[str, Any]]:
        """The inbox: every analysed tender with its decision, newest analysis first."""
        rows = []
        for p in sorted(analyses.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            a = json.loads(p.read_text("utf-8"))
            o = a["outcome"]
            reviewed = (reviews / f"{p.stem}.yaml").exists()
            rows.append(
                {
                    "number": p.stem,
                    "title": a["title"],
                    "decision": o["decision"],
                    "route": o["route"],
                    "decided_by": o["by"],
                    "confidence": o.get("confidence"),
                    "needs_info": [
                        n["key"] if isinstance(n, dict) else n for n in o.get("needs_info", [])
                    ],
                    "reviewed": reviewed,
                    **_tender(p.stem),
                }
            )
        return rows

    @app.get("/api/tenders/{n}")
    def detail(n: str) -> dict[str, Any]:
        """One tender: the decision with its clause, every field with its citation."""
        a = _analysis(n)
        review = reviews / f"{n}.yaml"
        return {
            "number": n,
            "title": a["title"],
            "outcome": a["outcome"],
            "fields": a["fields"],
            "requirements": a["requirements"],
            "events": a["events"],
            "review": yaml.safe_load(review.read_text("utf-8")) if review.exists() else None,
            **_tender(n),
        }

    @app.get("/api/tenders/{n}/progress")
    async def progress(n: str, pace: float = 0.6) -> StreamingResponse:
        """The graph's progress as server-sent events: one `node` event per finished node, then
        `done` with the outcome. Replays the saved analysis unless the server runs live."""
        a = _analysis(n)
        pace = min(max(pace, 0.0), 3.0)

        async def replay() -> AsyncIterator[str]:
            yield _sse("start", {"number": n, "mode": "replay"})
            for e in a["events"]:
                await asyncio.sleep(pace)
                yield _sse("node", e)
            yield _sse("done", a["outcome"])

        async def run_live() -> AsyncIterator[str]:
            from licita.cli import live_stream  # paid: only when LICITA_LIVE=1

            yield _sse("start", {"number": n, "mode": "live"})
            async for kind, data in live_stream(cfg, n):
                yield _sse(kind, data)

        gen = run_live() if live() else replay()
        return StreamingResponse(
            gen, media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    @app.post("/api/tenders/{n}/review")
    def review(n: str, body: ReviewIn) -> dict[str, Any]:
        """A person's go / no-go from the review inbox, kept as a label for the eval set."""
        a = _analysis(n)
        reviews.mkdir(parents=True, exist_ok=True)
        record = {
            "entry_id": a["entry_id"],
            "title": a["title"],
            "decision": body.decision,
            "reason": body.reason,
            "reviewed_by": body.reviewed_by,
            "reviewed_at": datetime.now(UTC).isoformat(),
            "model": {
                "decision": a["outcome"]["decision"],
                "route": a["outcome"]["route"],
                "confidence": a["outcome"].get("confidence"),
            },
        }
        path = reviews / f"{n}.yaml"
        path.write_text(yaml.safe_dump(record, sort_keys=False, allow_unicode=True), "utf-8")
        return {"saved": str(path), **record}

    @app.get("/api/questions")
    def questions() -> dict[str, Any]:
        """What Licita needs to know about the company, and what it knows."""
        ks = KnowledgeStore(cfg.placsp.db_path)
        try:
            company = cfg.knowledge.company_id
            qs = [
                {
                    "id": q.id,
                    "key": q.key,
                    "status": q.status,
                    "tenders": q.tenders,
                    "turns": [{"role": t.role, "text": t.text} for t in ks.turns(q.id)],
                }
                for q in ks.questions(company)
            ]
            facts = [
                {
                    "key": f.key,
                    "status": f.status,
                    "value": f.value,
                    "source": f.source,
                    "at": f.answered_at,
                }
                for f in ks.facts(company)
            ]
        finally:
            ks.close()
        return {"questions": qs, "facts": facts, "live": live()}

    @app.post("/api/questions/{qid}/answer")
    async def answer_question(qid: int, body: AnswerIn) -> dict[str, Any]:
        if not live():
            raise HTTPException(
                403, "answering calls a model: the server must run with LICITA_LIVE=1"
            )
        from licita.answers import FollowUp, Saved, answer
        from licita.llm.factory import LazyLLM
        from licita.llm.metered import Call, Metered

        ks = KnowledgeStore(cfg.placsp.db_path)
        calls: list[Call] = []
        choice = cfg.llm["fact_extraction"]
        llm = Metered(
            LazyLLM(choice),
            "fact_extraction",
            choice.usd_per_mtok_in,
            choice.usd_per_mtok_out,
            calls,
        )
        try:
            out = await answer(
                ks,
                llm,
                qid,
                body.text,
                answered_by="web",
                max_followups=cfg.knowledge.max_followups,
            )
        except ValueError as e:
            raise HTTPException(409, str(e)) from None
        finally:
            await llm.aclose()
            ks.close()
            from licita import budget

            budget.record(calls, run_id=f"answer-{qid}")
        if isinstance(out, FollowUp):
            return {"status": "followup", "question": out.question, "missing": out.missing}
        if isinstance(out, Saved):
            return {"status": "saved", "fact": out.fact.value, "tenders": out.tenders}
        return {"status": "incomplete", "missing": out.missing, "tenders": out.tenders}

    if WEB.exists():
        app.mount("/", StaticFiles(directory=WEB, html=True), name="web")
    return app


def _default() -> FastAPI:
    return create_app()


app = _default() if os.environ.get("LICITA_NO_APP") != "1" else FastAPI()
