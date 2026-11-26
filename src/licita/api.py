"""The HTTP API the web reads (FastAPI): the company's tenders and what it does with them, the
search job, the pliegos, and the company profile.

    uv run uvicorn licita.api:app --reload

Public by design, so nothing paid happens from the web unless the operator says so:
- the search job reads the feed and the rules for real (free) and replays each candidate's
  saved analysis (`runs/analyses/<n>.json`); LICITA_TODAY=YYYY-MM-DD pins the day (the saved
  analyses were run on 21 Nov) and then the cached feed is used, with no request to PLACSP;
- a tender's progress over SSE replays its saved analysis; a live run needs LICITA_LIVE=1;
- answering a company question calls a model (a cheap one), so it needs LICITA_LIVE=1 too.
Since 24 Nov nobody reviews by hand: a tender is discarded / candidate / question to the company
(`client_status`), and what the company does next (stage, trash, why it discards) lives in
`licita.tracking`. The front's build (web/dist) is served at / when present.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator, Callable
from datetime import date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from jsonschema import Draft202012Validator
from pydantic import BaseModel, Field

from licita.answers import missing_fields, open_knowledge
from licita.config import AppConfig, load_config
from licita.jobs import FeedResult, Jobs, ingest_recent, search_steps
from licita.knowledge import KnowledgeStore
from licita.placsp.feed import MADRID
from licita.profile import live_profile, load_profile
from licita.store import Store
from licita.tracking import REASONS, STAGES, TenderInfo, TrackingStore

ANALYSES = Path("runs/analyses")
PLIEGOS = Path("data/pliegos")
JOBS = Path("runs/jobs")
WEB = Path("web/dist")

IngestFactory = Callable[[AppConfig, date], FeedResult]


def live() -> bool:
    return os.environ.get("LICITA_LIVE") == "1"


def _sse(event: str, data: Any, id: int | None = None) -> str:
    head = f"id: {id}\n" if id is not None else ""
    return f"{head}event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


def _jsonable(x: Any) -> Any:
    if isinstance(x, Decimal):
        return float(x)
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, list | tuple):
        return [_jsonable(v) for v in x]
    return x


def _obj(x: Any) -> dict[str, Any]:
    out: dict[str, Any] = _jsonable(x)
    return out


class StateIn(BaseModel):
    stage: str | None = None
    notes: str | None = Field(default=None, max_length=10000)
    trashed: bool | None = None


class FeedbackIn(BaseModel):
    reason: str
    text: str = Field(default="", max_length=2000)
    action: str = Field(default="trash", pattern="^(trash|no_interesa)$")


class SuggestionIn(BaseModel):
    accept: bool
    value: dict[str, Any] | None = None


class FactIn(BaseModel):
    value: dict[str, Any]


class AnswerIn(BaseModel):
    text: str = Field(min_length=2, max_length=4000)


class SearchIn(BaseModel):
    today: date | None = None


def create_app(
    cfg: AppConfig | None = None,
    analyses: Path = ANALYSES,
    pliegos: Path = PLIEGOS,
    jobs_root: Path = JOBS,
    ingest: IngestFactory | None = None,
    pace: float = 0.35,
    web: Path = WEB,
) -> FastAPI:
    cfg = cfg or load_config()
    app = FastAPI(title="Licita", version="0.2.0")
    jobs = Jobs(jobs_root)
    company = cfg.knowledge.company_id

    def _ingest(c: AppConfig, today: date) -> FeedResult:
        return ingest_recent(c, today, c.placsp.search_max_pages)

    ingest_factory: IngestFactory = ingest or _ingest

    def _analysis(n: str) -> dict[str, Any]:
        p = analyses / f"{n}.json"
        if not n.isdigit() or not p.exists():
            raise HTTPException(404, f"no analysis for {n}")
        data: dict[str, Any] = json.loads(p.read_text("utf-8"))
        return data

    def _tracking() -> TrackingStore:
        return TrackingStore(cfg.placsp.db_path, company, cfg.knowledge.trash_retention_days)

    def _ks() -> KnowledgeStore:
        return open_knowledge(cfg, load_profile(cfg.rules.profile_path))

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
                "nuts": t.nuts,
            }
        )
        return feed[n]

    def _cost(a: dict[str, Any]) -> float:
        return round(sum(float(c.get("usd") or 0) for c in a.get("calls", [])), 5)

    def _row(n: str, a: dict[str, Any], st: Any) -> dict[str, Any]:
        o = a["outcome"]
        cons = o.get("cons") or []
        return {
            "number": n,
            "title": a["title"],
            "status": o.get("status") or "candidate",
            "decision": o["decision"],
            "decided_by": o["by"],
            "confidence": o.get("confidence"),
            "reason": o.get("reason", ""),
            "needs_info": [x["key"] if isinstance(x, dict) else x for x in o.get("needs_info", [])],
            "pros": len(o.get("pros") or []),
            "cons": len(cons),
            "proven": any(c.get("proven") for c in cons),
            "stage": st.stage,
            "trashed_at": st.trashed_at,
            "expires_at": st.expires_at(cfg.knowledge.trash_retention_days),
            "updated_at": st.updated_at,
            "cost_usd": _cost(a),
            **_tender(n),
        }

    def _documents(n: str) -> list[dict[str, Any]]:
        d = pliegos / n
        if not n.isdigit() or not d.is_dir():
            return []
        return [
            {"name": p.name, "doc": p.stem, "bytes": p.stat().st_size}
            for p in sorted(d.glob("*.pdf"))
        ]

    def _waits_on(n: str, key: str) -> bool:
        """Does the tender's current analysis still need this company fact? A tender with no
        saved analysis is taken as waiting (nothing says otherwise)."""
        p = analyses / f"{n}.json"
        if not p.exists():
            return True
        needs = json.loads(p.read_text("utf-8"))["outcome"].get("needs_info") or []
        return key in {x["key"] if isinstance(x, dict) else x for x in needs}

    def _open_questions(ks: KnowledgeStore) -> list[dict[str, Any]]:
        """The questions some tender is waiting on now. A question stays open in the store until
        it is answered, but a tender re-analysed since (and no longer asking) is not waiting for
        it: listing it asks the company for nothing that matters. `known` says the topic already
        has a complete fact, so the question asks for a detail more, from what is known."""
        out = []
        for q in ks.questions(company):
            waiting = [n for n in q.tenders if _waits_on(n, q.key)]
            if not waiting:
                continue
            f = ks.fact(company, q.key)
            out.append(
                {
                    "id": q.id,
                    "key": q.key,
                    "status": q.status,
                    "tenders": waiting,
                    "titles": {n: _title(n) for n in waiting},
                    "known": f is not None and f.status == "complete",
                    "turns": [{"role": t.role, "text": t.text} for t in ks.turns(q.id)],
                }
            )
        return out

    def _title(n: str) -> str:
        p = analyses / f"{n}.json"
        if p.exists():
            return str(json.loads(p.read_text("utf-8"))["title"])
        return n

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "live": live(), "today": os.environ.get("LICITA_TODAY")}

    # --- tenders ------------------------------------------------------------------------------

    def _all(trashed: bool) -> list[dict[str, Any]]:
        tr = _tracking()
        try:
            states, purged = tr.states(), tr.purged()
            rows = []
            for p in sorted(analyses.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
                n = p.stem
                if n in purged:
                    continue
                st = states.get(n) or tr.state(n)
                if st.trashed != trashed:
                    continue
                row = _row(n, json.loads(p.read_text("utf-8")), st)
                if trashed:  # the company's own reason, shown in the trash
                    fb = [h for h in tr.history(n) if h["kind"] == "feedback"]
                    row["discard"] = (
                        {"reason": fb[-1]["reason"], "text": fb[-1]["text"]} if fb else None
                    )
                rows.append(row)
            return rows
        finally:
            tr.close()

    @app.get("/api/tenders")
    def tenders() -> list[dict[str, Any]]:
        """The company's portal: every analysed tender with Licita's outcome and the company's
        stage, newest analysis first; the trash is apart."""
        return _all(trashed=False)

    @app.get("/api/trash")
    def trash() -> list[dict[str, Any]]:
        """What the company threw away, restorable until `expires_at`."""
        return _all(trashed=True)

    @app.get("/api/tenders/{n}")
    def detail(n: str) -> dict[str, Any]:
        """One tender: the outcome with its clause and proofs, every field with its citation,
        the requirement checks, the company's stage and history, and the pliegos."""
        a = _analysis(n)
        tr = _tracking()
        try:
            st = tr.state(n)
            history = tr.history(n)
        finally:
            tr.close()
        return {
            **_row(n, a, st),
            "outcome": a["outcome"],
            "fields": a["fields"],
            "requirements": a["requirements"],
            "events": a["events"],
            "notes": st.notes,
            "history": history,
            "documents": _documents(n),
            "calls": [
                {k: c.get(k) for k in ("role", "model", "input_tokens", "output_tokens", "usd")}
                for c in a.get("calls", [])
            ],
        }

    @app.patch("/api/tenders/{n}/state")
    def set_state(n: str, body: StateIn) -> dict[str, Any]:
        a = _analysis(n)
        if body.stage is not None and body.stage not in STAGES:
            raise HTTPException(422, f"stage must be one of {', '.join(STAGES)}")
        tr = _tracking()
        try:
            if body.stage is not None:
                tr.set_stage(n, body.stage)
            if body.notes is not None:
                tr.set_notes(n, body.notes)
            if body.trashed is True:
                tr.trash(n)
            elif body.trashed is False:
                tr.restore(n)
            return _row(n, a, tr.state(n))
        finally:
            tr.close()

    @app.post("/api/tenders/{n}/feedback")
    def feedback(n: str, body: FeedbackIn) -> dict[str, Any]:
        """The company discards a tender and says why. The reason is kept (a future label) and,
        when it says something lasting about the company, becomes a profile suggestion that
        only the company can accept."""
        a = _analysis(n)
        if body.reason not in REASONS:
            raise HTTPException(422, f"reason must be one of {', '.join(REASONS)}")
        fields = a.get("fields", {})

        def text(name: str) -> str | None:
            v = (fields.get(name) or {}).get("value")
            return v if isinstance(v, str) and v.strip() else None

        budget = _tender(n).get("budget_eur") or (fields.get("budget_eur") or {}).get("value")
        info = TenderInfo(
            title=a["title"],
            budget_eur=float(budget) if isinstance(budget, int | float | Decimal) else None,
            contract_object=text("contract_object"),
            execution_place=text("execution_place"),
        )
        profile = load_profile(cfg.rules.profile_path)
        ks = _ks()
        tr = _tracking()
        try:
            facts = {f.key: f for f in ks.facts(company)}
            if body.action == "no_interesa":
                tr.set_stage(n, "no_interesa")
            else:
                tr.trash(n)
            s = tr.feedback(
                n,
                body.reason,
                body.text,
                info,
                facts,
                (float(profile.budget_eur.min), float(profile.budget_eur.max)),
            )
            return {
                "tender": _row(n, a, tr.state(n)),
                "suggestion": None if s is None else s.__dict__,
            }
        finally:
            tr.close()
            ks.close()

    @app.get("/api/tenders/{n}/documents/{name}")
    def document(n: str, name: str) -> FileResponse:
        """A pliego as downloaded from PLACSP (only the files listed for the tender)."""
        allowed = {d["name"] for d in _documents(n)}
        if name not in allowed:
            raise HTTPException(404, "no such document")
        return FileResponse(pliegos / n / name, media_type="application/pdf")

    @app.get("/api/tenders/{n}/progress")
    async def progress(n: str, pace: float = 0.6) -> StreamingResponse:
        """One tender's graph as server-sent events: one `node` event per finished node, then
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

    # --- the search job -----------------------------------------------------------------------

    @app.post("/api/search")
    async def search(body: SearchIn | None = None) -> dict[str, Any]:
        """Start «Búscame licitaciones» (or join the one running)."""
        pinned = (body.today if body else None) or (
            date.fromisoformat(os.environ["LICITA_TODAY"])
            if os.environ.get("LICITA_TODAY")
            else None
        )
        day = pinned or datetime.now(MADRID).date()
        now = datetime.combine(day, time(9), MADRID)
        profile = load_profile(cfg.rules.profile_path)
        ks = _ks()
        try:
            live_p = live_profile(profile, ks.facts(company))
        finally:
            ks.close()
        run: Callable[[], FeedResult] | None = None
        if pinned is None:

            def run() -> FeedResult:
                return ingest_factory(cfg, day)

        job = jobs.start(search_steps(cfg, live_p, analyses, now, run, pace))
        return job.info()

    @app.get("/api/jobs")
    def list_jobs() -> dict[str, Any]:
        active = jobs.active()
        return {"active": active.info() if active else None, "recent": jobs.list()}

    @app.get("/api/jobs/{job_id}/events")
    async def job_events(
        job_id: str, after: int = -1, last_event_id: str | None = Header(default=None)
    ) -> StreamingResponse:
        """The job's events as SSE, resumable: from `after`, or from the Last-Event-ID the
        browser sends when it reconnects."""
        if jobs.get(job_id) is None:
            raise HTTPException(404, "no such job")
        if last_event_id is not None and last_event_id.isdigit():
            after = max(after, int(last_event_id))

        async def gen() -> AsyncIterator[str]:
            async for e in jobs.follow(job_id, after):
                yield _sse(e["type"], e, id=e["seq"])

        return StreamingResponse(
            gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
        )

    # --- the company --------------------------------------------------------------------------

    @app.get("/api/company")
    def company_profile() -> dict[str, Any]:
        """The company as Licita reads it: the seed, the live profile, every current fact with
        its key's definition, the open questions and the pending suggestions."""
        profile = load_profile(cfg.rules.profile_path)
        ks = _ks()
        tr = _tracking()
        try:
            facts = ks.facts(company)
            current = {f.key: f for f in facts}
            keys = [
                {
                    "key": k.key,
                    "kind": k.kind,
                    "description": k.description,
                    "question": k.question_template,
                    "schema": k.json_schema,
                    "fact": None
                    if (f := current.get(k.key)) is None
                    else {
                        "value": f.value,
                        "status": f.status,
                        "source": f.source,
                        "at": f.answered_at,
                        "origin_tender": f.origin_tender,
                    },
                }
                for k in ks.fact_keys()
            ]
            questions = _open_questions(ks)
            suggestions = [s.__dict__ for s in tr.suggestions()]
            live_p = live_profile(profile, facts)
        finally:
            tr.close()
            ks.close()
        return _obj(
            {
                "name": profile.name,
                "city": profile.city,
                "summary": profile.summary,
                "cpv_prefixes": profile.cpv_prefixes,
                "budget_eur": {"min": profile.budget_eur.min, "max": profile.budget_eur.max},
                "regions": profile.regions,
                "languages": profile.languages,
                "solvency": live_p.solvency.model_dump(),
                "keys": keys,
                "questions": questions,
                "suggestions": suggestions,
                "live": live(),
            }
        )

    @app.put("/api/company/facts/{key}")
    def put_fact(key: str, body: FactIn) -> dict[str, Any]:
        """The company edits what Licita knows about it: a new current fact (history kept)."""
        ks = _ks()
        try:
            fk = ks.key(key)
            if fk is None:
                raise HTTPException(404, f"unknown key {key}")
            schema = {k: v for k, v in fk.json_schema.items() if k != "required"}
            errors = [e.message for e in Draft202012Validator(schema).iter_errors(body.value)]
            if errors:
                raise HTTPException(422, "; ".join(errors[:3]))
            missing = missing_fields(fk.json_schema, body.value)
            f = ks.add_fact(
                company,
                key,
                body.value,
                status="incomplete" if missing else "complete",
                source="manual",
                answered_by="web",
            )
            return _obj({"key": key, "status": f.status, "missing": missing, "value": f.value})
        finally:
            ks.close()

    @app.post("/api/company/suggestions/{sid}")
    def resolve_suggestion(sid: int, body: SuggestionIn) -> dict[str, Any]:
        ks = _ks()
        tr = _tracking()
        try:
            try:
                s = tr.resolve(sid, body.accept, ks, body.value)
            except KeyError:
                raise HTTPException(404, "no such suggestion") from None
            except ValueError as e:
                raise HTTPException(409, str(e)) from None
            return s.__dict__
        finally:
            tr.close()
            ks.close()

    @app.get("/api/questions")
    def questions() -> dict[str, Any]:
        """What Licita needs to know about the company, and what it knows."""
        ks = KnowledgeStore(cfg.placsp.db_path)
        try:
            qs = _open_questions(ks)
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

    if (web / "index.html").exists():
        # the front is a single-page app: its routes (/a/t/123) are the index, files are files
        if (web / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")
        root = web.resolve()

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            if path.startswith("api/"):
                raise HTTPException(404, "no such endpoint")
            f = (root / path).resolve()
            if path and f.is_file() and root in f.parents:
                return FileResponse(f)
            return FileResponse(root / "index.html")

    return app


def _default() -> FastAPI:
    return create_app()


app = _default() if os.environ.get("LICITA_NO_APP") != "1" else FastAPI()
