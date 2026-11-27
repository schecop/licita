"""«Buscar licitaciones»: the whole path as a background job, to leave and come back to.

    POST /api/search          -> a job id; the job runs in this process
    GET  /api/jobs/{id}/events -> its events as SSE, from the start or from Last-Event-ID

A job is a list of events appended to `runs/jobs/<id>.jsonl` as it runs. The file is the only
state that matters: a client that leaves and comes back reads it from where it stopped, and a
finished job reads exactly as it ran. The alternative, a task queue (Celery, Redis, SQS), buys
retries and workers on other machines, which one company and one nightly job do not need yet.

The steps, each one a few events with a sentence for the person watching:
1. read the PLACSP feed, cache-first and throttled (`licita.placsp.fetch`), the newest pages only:
   a full catch-up is `licita ingest`, not a button;
2. screen the open tenders with the rules over the live profile (code, no model);
3. analyse each candidate: today a replay of its saved analysis (`runs/analyses/<n>.json`),
   since pliegos cannot be downloaded by script (PLACSP rejects automated clients, D1) and the
   API budget is nearly spent. A candidate with no pliegos yet is reported as pending;
4. a summary: discarded, candidates, questions to the company.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import httpx

from licita.config import AppConfig
from licita.placsp.feed import MADRID, Tender
from licita.placsp.fetch import FeedFetcher
from licita.profile import CompanyProfile
from licita.rules import screen
from licita.store import Store

JOBS = Path("runs/jobs")

NODE_TEXT = {
    "screen": "Reglas de la empresa",
    "load_documents": "Leyendo los pliegos",
    "retrieve": "Buscando los pasajes que importan",
    "extract": "Extrayendo presupuesto, plazos, solvencia y criterios",
    "requirements": "Comprobando requisitos frente al perfil",
    "decide": "Decidiendo con la cláusula citada",
}
STATUS_TEXT = {
    "discarded": "descartada",
    "candidate": "candidata",
    "needs_info": "pregunta a la empresa",
}


@dataclass(frozen=True)
class FeedResult:
    pages: int
    downloaded: int
    cached: int
    changed: int


Ingest = Callable[[], FeedResult]


def ingest_recent(cfg: AppConfig, today: date, max_pages: int) -> FeedResult:
    """The newest feed pages into the store (cache-first, throttled): at most `max_pages`."""
    store = Store(cfg.placsp.db_path)
    try:
        newest = store.newest()
        floor = datetime.combine(today - timedelta(days=1), time.min, MADRID)
        since = max(newest, floor) if newest is not None else floor
        with httpx.Client(timeout=120) as client:
            fetcher = FeedFetcher(
                client=client,
                cache_dir=cfg.placsp.cache_dir,
                feed_url=cfg.placsp.feed_url,
                throttle_s=cfg.placsp.throttle_seconds,
                max_pages=max_pages,
            )
            walk = fetcher.walk_since(since, today)
        changed = sum(store.upsert(p.tenders) for p in walk.pages)
        for p in walk.pages:
            store.mark_deleted(p.deleted)
        return FeedResult(len(walk.pages), walk.downloaded, walk.cached, changed)
    finally:
        store.close()


def _short(text: str, limit: int = 90) -> str:
    """Cut at a word, with an ellipsis: never half a word."""
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def _summary(node: str, e: dict[str, Any]) -> str:
    """One line per graph node, from its saved summary."""
    if node == "screen":
        rules = e.get("rules") or {}
        ok = sum(1 for v in rules.values() if v == "pass")
        return f"{ok}/{len(rules)} reglas superadas"
    if node == "load_documents":
        docs = e.get("documents") or []
        return ", ".join(str(d) for d in docs) or "sin documentos"
    if node == "retrieve":
        return f"{e.get('pages', '?')} páginas, {e.get('chunks', '?')} fragmentos indexados"
    if node == "extract":
        fields = e.get("fields") or {}
        ok = sum(1 for v in fields.values() if v in ("verified", "explicit_none"))
        return f"{ok}/{len(fields)} campos con cita verificada"
    if node == "requirements":
        reqs = e.get("requirements") or {}
        fails = sum(1 for v in reqs.values() if v == "fail")
        opens = sum(1 for v in reqs.values() if v == "open")
        return f"{len(reqs)} requisitos: {fails} no cumplidos, {opens} abiertos"
    if node == "decide":
        o = e.get("outcome") or {}
        return STATUS_TEXT.get(str(o.get("status")), str(o.get("decision")))
    return ""


@dataclass
class Job:
    id: str
    path: Path
    started_at: datetime
    status: str = "running"  # running | done | error
    task: asyncio.Task[None] | None = field(default=None, repr=False)

    def info(self) -> dict[str, Any]:
        return {"id": self.id, "status": self.status, "started_at": self.started_at.isoformat()}


def read_events(path: Path, after: int = -1) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    events = [json.loads(line) for line in path.read_text("utf-8").splitlines() if line.strip()]
    return [e for e in events if e["seq"] > after]


class Jobs:
    """The search jobs of this process, each writing its events to its own file."""

    def __init__(self, root: Path = JOBS) -> None:
        self.root = root
        self.jobs: dict[str, Job] = {}

    def get(self, job_id: str) -> Job | None:
        if job_id in self.jobs:
            return self.jobs[job_id]
        path = self.root / f"{job_id}.jsonl"
        if not path.exists():
            return None
        events = read_events(path)
        status = (
            events[-1]["type"] if events and events[-1]["type"] in ("done", "error") else "lost"
        )
        started = datetime.fromisoformat(events[0]["at"]) if events else datetime.now(UTC)
        return Job(job_id, path, started, status)  # from an earlier process: finished or lost

    def list(self, limit: int = 10) -> list[dict[str, Any]]:
        ids = {p.stem for p in self.root.glob("*.jsonl")} | set(self.jobs)
        found = [j for i in ids if (j := self.get(i)) is not None]
        found.sort(key=lambda j: j.started_at, reverse=True)
        return [j.info() for j in found[:limit]]

    def active(self) -> Job | None:
        return next((j for j in self.jobs.values() if j.status == "running"), None)

    def start(self, steps: Callable[[Callable[..., None]], AsyncIterator[None]]) -> Job:
        """Run `steps` in the background; it reports through the `emit` it is given."""
        if (running := self.active()) is not None:
            return running  # one search at a time: a second click joins the first
        self.root.mkdir(parents=True, exist_ok=True)
        job_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
        job = Job(job_id, self.root / f"{job_id}.jsonl", datetime.now(UTC))
        seq = 0

        def emit(type: str, message: str = "", **data: Any) -> None:
            nonlocal seq
            event = {
                "seq": seq,
                "type": type,
                "message": message,
                "at": datetime.now(UTC).isoformat(),
                **data,
            }
            seq += 1
            with job.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")

        async def run() -> None:
            try:
                async for _ in steps(emit):
                    pass
                job.status = "done"
            except Exception as e:  # the job reports its failure; the server keeps running
                emit("error", f"La búsqueda se ha detenido: {e}")
                job.status = "error"

        job.task = asyncio.get_running_loop().create_task(run())
        self.jobs[job_id] = job
        return job

    async def follow(
        self, job_id: str, after: int = -1, poll: float = 0.2
    ) -> AsyncIterator[dict[str, Any]]:
        """Every event after `after`, waiting for new ones until the job ends."""
        job = self.get(job_id)
        if job is None:
            return
        while True:
            fresh = read_events(job.path, after)
            for e in fresh:
                after = e["seq"]
                yield e
                if e["type"] in ("done", "error"):
                    return
            alive = job.status == "running" and job.task is not None and not job.task.done()
            if not alive and not fresh:
                return  # finished, failed, or its task died: nothing more will come
            await asyncio.sleep(poll)


def search_steps(
    cfg: AppConfig,
    profile: CompanyProfile,
    analyses: Path,
    now: datetime,
    ingest: Ingest | None,
    pace: float = 0.35,
) -> Callable[[Callable[..., None]], AsyncIterator[None]]:
    """The four steps of a search, as the job's body. `ingest` None skips the network (the demo
    day is in the past, so the cached feed is the day's feed)."""

    async def steps(emit: Callable[..., None]) -> AsyncIterator[None]:
        emit("start", "Inicio de la búsqueda de licitaciones", today=now.date())
        yield None

        emit("step", "Leyendo las novedades de la Plataforma de Contratación", step="feed")
        if ingest is None:
            emit("log", "Feed del día ya descargado (sin peticiones a PLACSP)")
        else:
            try:
                r = await asyncio.to_thread(ingest)
                emit(
                    "log",
                    f"{r.pages} páginas del feed ({r.downloaded} descargadas, {r.cached} en caché):"
                    " "
                    f"{r.changed} licitaciones nuevas o actualizadas",
                )
            except Exception as err:
                emit(
                    "warn",
                    f"PLACSP no responde ({type(err).__name__}): "
                    "la búsqueda continúa con los datos guardados",
                )
        emit("step_done", "Feed leído", step="feed")
        yield None

        emit("step", "Aplicando las reglas del perfil (CPV, importe, plazo)", step="rules")

        def open_tenders() -> list[Tender]:  # in a thread: ~13k rows parsed from JSON
            store = Store(cfg.placsp.db_path)
            try:
                return store.tenders("PUB")
            finally:
                store.close()

        tenders = await asyncio.to_thread(open_tenders)
        screened = [screen(t, profile, now, cfg.rules.min_days_to_deadline) for t in tenders]
        candidates = [s for s in screened if not s.no_go]
        it = sum(
            1 for s in screened if any(r.rule == "cpv" and r.verdict == "pass" for r in s.results)
        )
        emit(
            "log",
            f"{len(screened):,} licitaciones abiertas → {it} del sector de la empresa (CPV) → "
            f"{len(candidates)} pasan todas las reglas".replace(",", "."),
            open=len(screened),
            sector=it,
            candidates=len(candidates),
        )
        emit("step_done", "Reglas aplicadas", step="rules")
        yield None

        numbers = [s.tender.entry_id.rsplit("/", 1)[-1] for s in candidates]
        saved = [n for n in numbers if (analyses / f"{n}.json").exists()]
        pending = [s for s, n in zip(candidates, numbers, strict=True) if n not in saved]
        emit(
            "step",
            f"Lectura de los pliegos de {len(saved)} licitaciones que cumplen las reglas",
            step="analyse",
            total=len(saved),
        )
        counts = {"discarded": 0, "candidate": 0, "needs_info": 0}
        for i, n in enumerate(saved, 1):
            a = json.loads((analyses / f"{n}.json").read_text("utf-8"))
            emit("tender_start", a["title"], number=n, index=i, total=len(saved))
            for e in a["events"]:
                await asyncio.sleep(pace)
                node = str(e.get("node"))
                emit(
                    "node",
                    NODE_TEXT.get(node, node),
                    number=n,
                    node=node,
                    detail=_summary(node, e),
                )
                yield None
            o = a["outcome"]
            status = str(o.get("status") or "candidate")
            counts[status] = counts.get(status, 0) + 1
            emit(
                "tender_done",
                f"{STATUS_TEXT.get(status, status).capitalize()}: {o.get('reason', '')}",
                number=n,
                status=status,
                title=a["title"],
                decision=o.get("decision"),
                decided_by=o.get("by"),
                proven=any(c.get("proven") for c in o.get("cons") or []),
            )
            yield None
        for s in pending[:8]:
            emit(
                "log",
                f"Pliegos pendientes de descarga: {_short(s.tender.title)}",
                number=s.tender.entry_id.rsplit("/", 1)[-1],
            )
        if len(pending) > 8:
            emit("log", f"… y {len(pending) - 8} licitaciones más con los pliegos pendientes")
        emit("step_done", "Análisis terminado", step="analyse")
        emit(
            "done",
            f"{counts['candidate']} candidatas, {counts['needs_info']} datos pendientes y "
            f"{counts['discarded']} descartadas con su cláusula",
            counts=counts,
            analysed=saved,
            pending=len(pending),
        )
        yield None

    return steps
