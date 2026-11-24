"""`licita` command line. Subcommands arrive with their slice (ingest, inbox, analyse, eval...)."""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import sys
from collections.abc import AsyncIterator, Sequence
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import httpx

from licita import budget
from licita.answers import (
    FollowUp,
    ReadingFailed,
    Saved,
    answer,
    load_taxonomy,
    open_question,
    seed_facts,
)
from licita.config import AppConfig, load_config
from licita.env import MissingSecretError, load_env
from licita.evals.run import run_eval
from licita.graph import Deps, Event, record, stream
from licita.knowledge import KnowledgeStore
from licita.llm.factory import LazyLLM, build_embedder, build_reranker
from licita.llm.metered import Call, Metered
from licita.placsp.audit import audit
from licita.placsp.feed import MADRID, parse_page
from licita.placsp.fetch import FeedFetcher, NotAFeedError
from licita.profile import SOLVENCY_KEY, CompanyProfile, load_profile, solvency_seed
from licita.rules import Screening, screen
from licita.store import Store
from licita.tracing import LangfuseExporter, Trace

ANALYSES = Path("runs/analyses")  # one JSON per tender analysed (gitignored, like runs/)


def _ingest(
    cfg: AppConfig, today: date, days: int | None, refresh: bool, client: httpx.Client
) -> int:
    """Incremental by default: walk back to the newest update already stored.

    An empty store (or --days) walks back to midnight N days ago. A weekday is ~3,000 updates,
    ~7 pages of ~15 MB, so a first run is the expensive one.
    """
    store = Store(cfg.placsp.db_path)
    newest = store.newest()
    if days is None and newest is not None:
        since = newest
    else:
        since = datetime.combine(today - timedelta(days=days or 1), time.min, MADRID)
    fetcher = FeedFetcher(
        client=client,
        cache_dir=cfg.placsp.cache_dir,
        feed_url=cfg.placsp.feed_url,
        throttle_s=cfg.placsp.throttle_seconds,
        max_pages=cfg.placsp.max_pages,
    )
    try:
        try:
            walk = fetcher.walk_since(since, today, refresh=refresh)
        except NotAFeedError as e:
            print(f"error: {e}")
            print("PLACSP may be down for maintenance; nothing was stored.")
            return 1
        changed = sum(store.upsert(p.tenders) for p in walk.pages)
        deleted = sum(store.mark_deleted(p.deleted) for p in walk.pages)
        entries = sum(len(p.tenders) for p in walk.pages)
        print(
            f"{len(walk.pages)} pages ({walk.downloaded} downloaded, {walk.cached} cached), "
            f"{entries} entries since {since:%Y-%m-%d %H:%M}: {changed} new or updated, "
            f"{deleted} withdrawn; {store.count()} tenders in the store"
        )
        if not walk.complete:
            oldest = min(p.oldest for p in walk.pages if p.oldest is not None)
            print(
                f"warning: stopped at max_pages={cfg.placsp.max_pages}; "
                f"updates between {since:%Y-%m-%d %H:%M} and {oldest:%Y-%m-%d %H:%M} not read"
            )
        for w in audit(walk.pages, cfg.placsp.audit_max_missing).warnings:
            print(f"warning: {w}")
    finally:
        store.close()
    return 0


def _audit_feed(cfg: AppConfig, paths: Sequence[Path]) -> int:
    """Re-parse cached pages (no network) and check field coverage. Exit 1 on any warning."""
    files = list(paths) or sorted(cfg.placsp.cache_dir.glob("*.atom"))
    pages = [parse_page(f.read_bytes()) for f in files]
    result = audit(pages, cfg.placsp.audit_max_missing)
    print(f"{len(files)} cached pages: {result.report()}")
    return 1 if result.warnings else 0


def _line(s: Screening) -> str:
    t = s.tender
    deadline = f"{t.deadline:%d %b}" if t.deadline else "—"
    money = f"€{t.budget_eur:,.0f}" if t.budget_eur is not None else "€?"
    return f"{deadline:>6}  {money:>12}  {t.title[:80]}\n{'':22}{t.buyer or ''}"


def _inbox(cfg: AppConfig, now: datetime, show_no_go: bool) -> None:
    profile = load_profile(cfg.rules.profile_path)
    store = Store(cfg.placsp.db_path)
    try:
        tenders = store.tenders(status="PUB")
    finally:
        store.close()
    screened = [screen(t, profile, now, cfg.rules.min_days_to_deadline) for t in tenders]
    candidates = sorted(
        (s for s in screened if not s.no_go), key=lambda s: s.tender.deadline or now
    )
    print(f"{len(candidates)} candidates of {len(screened)} open tenders for {profile.name}\n")
    for s in candidates:
        print(_line(s))
        for r in s.open:
            print(f"{'':22}? {r.rule}: {r.reason}")
    if show_no_go:
        print("\nno-go by rules:")
        for s in screened:
            if s.no_go and any(r.rule == "cpv" and r.verdict == "pass" for r in s.results):
                print(_line(s))
                for r in s.failed:
                    print(f"{'':22}✗ {r.rule}: {r.reason}")
        others = sum(
            1 for s in screened if any(r.rule == "cpv" and r.verdict == "fail" for r in s.failed)
        )
        print(f"\n(+ {others} outside the profile's CPV codes, not listed)")


def print_event(e: Event) -> None:
    s = dict(e.summary)  # a copy: the event itself stays whole
    o = s.pop("outcome", None)
    detail = json.dumps(s, ensure_ascii=False, default=str) if s else ""
    print(f"  ✓ {e.node:15} {detail}")
    if o:
        print(f"  → {o['decision'] or 'sin decisión'} ({o['route']}, por {o['by']}): {o['reason']}")
        if o.get("needs_info"):
            print(f"  ? falta saber de la empresa: {', '.join(o['needs_info'])}")


def _knowledge(cfg: AppConfig, profile: CompanyProfile) -> KnowledgeStore:
    """The company knowledge, with the seed taxonomy and the onboarding facts loaded (both are
    no-ops once done: unchanged keys are not re-versioned, learned facts never overwritten)."""
    ks = KnowledgeStore(cfg.placsp.db_path)
    load_taxonomy(ks, cfg.knowledge.taxonomy_path)
    seed = {SOLVENCY_KEY: solvency_seed(profile), **profile.knowledge}
    seed_facts(ks, cfg.knowledge.company_id, seed, answered_by="onboarding")
    return ks


def _build_deps(
    cfg: AppConfig, now: datetime
) -> tuple[Deps, dict[str, Metered], KnowledgeStore, list[Call]]:
    """The graph's dependencies with the models in config, metered, and the company knowledge."""
    calls: list[Call] = []
    roles = {}
    for role in ("extraction", "decision"):
        choice = cfg.llm[role]
        roles[role] = Metered(
            LazyLLM(choice), role, choice.usd_per_mtok_in, choice.usd_per_mtok_out, calls
        )
    profile = load_profile(cfg.rules.profile_path)
    ks = _knowledge(cfg, profile)
    deps = Deps(
        cfg,
        profile,
        roles["extraction"],
        roles["decision"],
        build_embedder(cfg.llm.get("embeddings"), calls),
        now,
        extraction_mode=cfg.llm["extraction"].structured_output,
        decision_mode=cfg.llm["decision"].structured_output,
        calls=calls,
        facts=ks.facts(cfg.knowledge.company_id),
        catalogue=ks.fact_keys(),
        reranker=build_reranker(cfg.llm.get("rerank"), calls),
    )
    return deps, roles, ks, calls


async def live_stream(cfg: AppConfig, entry: str) -> AsyncIterator[tuple[str, Any]]:
    """`licita analyse` for the API (LICITA_LIVE=1): ("node", summary) per finished node, then
    ("done", outcome); the analysis is saved and questions opened as on the command line."""
    store = Store(cfg.placsp.db_path)
    try:
        tender = store.get(entry)
    finally:
        store.close()
    if tender is None:
        yield "error", {"message": f"no tender {entry} in the store"}
        return
    now = datetime.now(MADRID)
    deps, roles, ks, calls = _build_deps(cfg, now)
    number = tender.entry_id.rsplit("/", 1)[-1]
    try:
        async for item in stream(deps, tender):
            if isinstance(item, Event):
                yield "node", {"node": item.node, **item.summary}
            else:
                data = record(item)
                ANALYSES.mkdir(parents=True, exist_ok=True)
                (ANALYSES / f"{number}.json").write_text(
                    json.dumps(data, ensure_ascii=False, indent=1, default=str), "utf-8"
                )
                o = item.outcome
                ks.record_decision(f"{number}@{now.isoformat()}", list(o.facts_used))
                for need in o.needs_info:
                    open_question(ks, cfg.knowledge.company_id, need.key, number)
                yield "done", data["outcome"]
    finally:
        for m in roles.values():
            await m.aclose()
        ks.close()
        budget.record(calls, run_id=f"api-analyse-{number}")


def _analyse(cfg: AppConfig, entry: str, now: datetime) -> int:
    """One tender through the graph with the models in config. Paid calls happen only if the
    tender passes the rules and has documents in `analysis.pliegos_dir`; the estimate is printed
    and checked against the cap first."""
    store = Store(cfg.placsp.db_path)
    try:
        tender = store.get(entry)
    finally:
        store.close()
    if tender is None:
        print(f"no tender {entry} in the store (run `licita ingest`)")
        return 1
    deps, roles, ks, calls = _build_deps(cfg, now)
    company = cfg.knowledge.company_id
    prices = {r: m.prices for r, m in roles.items()}
    print(budget.check(budget.estimate(1, prices)))
    print(tender.title[:90])
    print(tender.buyer or "")
    number = tender.entry_id.rsplit("/", 1)[-1]
    exporter = LangfuseExporter.from_env()
    trace = Trace("tender", tender_id=tender.entry_id) if exporter else None

    async def run() -> None:
        try:
            async for item in stream(deps, tender, trace):
                if isinstance(item, Event):
                    print_event(item)
                else:
                    out = ANALYSES / f"{tender.entry_id.rsplit('/', 1)[-1]}.json"
                    out.parent.mkdir(parents=True, exist_ok=True)
                    data = json.dumps(record(item), ensure_ascii=False, indent=1, default=str)
                    out.write_text(data, "utf-8")
                    print(f"  saved {out}")
                    o = item.outcome
                    ks.record_decision(f"{number}@{now.isoformat()}", list(o.facts_used))
                    for need in o.needs_info:  # asked once per key, whatever the tender
                        qid = open_question(ks, company, need.key, number)
                        q = ks.question(qid)
                        assert q is not None
                        print(
                            f"  pregunta #{qid} ({need.key}), {len(q.tenders)} pliego(s) esperando"
                        )
            if exporter and trace:
                await exporter.export(trace)
        finally:
            for m in roles.values():
                await m.aclose()
            if exporter:
                await exporter.aclose()
            ks.close()

    try:
        asyncio.run(run())
    except MissingSecretError as e:  # LazyLLM: only raised once a model is really needed
        print(f"error: {e}")
        return 1
    finally:
        spent = budget.record(calls, run_id=f"analyse-{entry}")
    print(f"{len(calls)} model calls, ${spent:.4f}")
    return 0


def _questions(cfg: AppConfig) -> int:
    """The question queue: what Licita needs to know about the company, most tenders first."""
    ks = _knowledge(cfg, load_profile(cfg.rules.profile_path))
    try:
        qs = ks.questions(cfg.knowledge.company_id)
        if not qs:
            print("no open questions")
        for q in qs:
            last = ks.turns(q.id)[-1]
            print(
                f"#{q.id} [{q.status}] {q.key} · {len(q.tenders)} pliego(s): {', '.join(q.tenders)}"
            )
            print(f"    {last.text}")
        known = ks.facts(cfg.knowledge.company_id)
        print()
        print(f"{len(known)} facts known: " + ", ".join(f"{f.key} ({f.status})" for f in known))
    finally:
        ks.close()
    return 0


def _answer(cfg: AppConfig, question_id: int, text: str, by: str) -> int:
    """Answer a question as the company: stored only when complete, else Licita asks back."""
    ks = _knowledge(cfg, load_profile(cfg.rules.profile_path))
    calls: list[Call] = []
    choice = cfg.llm["fact_extraction"]
    llm = Metered(
        LazyLLM(choice), "fact_extraction", choice.usd_per_mtok_in, choice.usd_per_mtok_out, calls
    )

    async def run() -> int:
        try:
            out = await answer(
                ks,
                llm,
                question_id,
                text,
                answered_by=by,
                max_followups=cfg.knowledge.max_followups,
            )
        finally:
            await llm.aclose()
        if isinstance(out, FollowUp):
            print(f"Licita: {out.question}")
            print(f'(responde con: licita answer {question_id} "...")')
        elif isinstance(out, Saved):
            print(f"guardado: {out.fact.key} = {json.dumps(out.fact.value, ensure_ascii=False)}")
            for n in out.tenders:
                print(f"  re-decidir: licita analyse {n}")
        else:
            print(f"guardado incompleto ({', '.join(out.missing)} sin responder): a revisión")
        return 0

    try:
        return asyncio.run(run())
    except ReadingFailed as e:
        print(f"Licita no pudo leer la respuesta ({e}). No se ha guardado ni cuenta como intento:")
        print(f'vuelve a enviarla con licita answer {question_id} "..."')
        return 1
    except (MissingSecretError, ValueError) as e:
        print(f"error: {e}")
        return 1
    finally:
        ks.close()
        budget.record(calls, run_id=f"answer-{question_id}")


def main(
    argv: Sequence[str] | None = None,
    client: httpx.Client | None = None,
    cfg: AppConfig | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="licita",
        description="Match public tenders (PLACSP) against a company profile, with cited go/no-go.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("budget", help="show what the paid API calls have cost so far")
    ingest = sub.add_parser("ingest", help="read the PLACSP feed back N days into the store")
    ingest.add_argument(
        "--days",
        type=int,
        default=None,
        help="walk back to midnight N days ago (default: since the newest stored update)",
    )
    ingest.add_argument("--today", type=date.fromisoformat, default=None)
    ingest.add_argument("--refresh", action="store_true", help="re-download today's head page")
    audit_feed = sub.add_parser(
        "audit-feed", help="re-parse cached feed pages and check how complete the fields are"
    )
    audit_feed.add_argument("pages", nargs="*", type=Path, help="default: every cached page")
    analyse = sub.add_parser("analyse", help="run one tender through the analysis graph")
    analyse.add_argument("entry", help="ATOM entry id, or its number (e.g. 20913966)")
    analyse.add_argument("--today", type=date.fromisoformat, default=None)
    evaluate = sub.add_parser(
        "eval", help="score saved analyses against the labels (no model calls)"
    )
    evaluate.add_argument(
        "--split",
        choices=["dev", "heldout", "all"],
        default="dev",
        help="labels to score (default dev; the coach never reads heldout)",
    )
    sub.add_parser("questions", help="what Licita needs to know about the company")
    coach = sub.add_parser("coach", help="improve the extraction prompt on dev, measure on heldout")
    coach.add_argument("--run", action="store_true", help="run it (default: plan and cost only)")
    reply = sub.add_parser("answer", help="answer a question as the company")
    reply.add_argument("question", type=int, help="question number (see `licita questions`)")
    reply.add_argument("text", help="the answer, in your own words")
    reply.add_argument("--by", default="cli", help="who answers (default: cli)")
    inbox = sub.add_parser("inbox", help="open tenders that pass the deterministic rules")
    inbox.add_argument("--today", type=date.fromisoformat, default=None)
    inbox.add_argument("--no-go", action="store_true", help="also list IT tenders the rules drop")
    args = parser.parse_args(argv)
    load_env()  # keys for the models and Langfuse; variables already set in the shell win
    # Windows consoles and pipes default to cp1252: Spanish text and ✓ would crash print()
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if args.command == "budget":
        print(f"spent ${budget.spent():.4f} of ${budget.CAP_USD}")
        return 0
    cfg = cfg or load_config()
    if args.command == "audit-feed":
        return _audit_feed(cfg, args.pages)
    if args.command == "eval":
        return run_eval(cfg, None if args.split == "all" else args.split)
    if args.command == "coach":
        from licita.coach.cli import coach_cli

        return coach_cli(cfg, args.run)
    if args.command == "questions":
        return _questions(cfg)
    if args.command == "answer":
        return _answer(cfg, args.question, args.text, args.by)
    today = args.today or datetime.now(MADRID).date()
    if args.command == "ingest":
        with client or httpx.Client(follow_redirects=True) as c:
            return _ingest(cfg, today, args.days, args.refresh, c)
    elif args.command == "analyse":
        now = (
            datetime.now(MADRID) if args.today is None else datetime.combine(today, time(9), MADRID)
        )
        return _analyse(cfg, args.entry, now)
    elif args.command == "inbox":
        now = (
            datetime.now(MADRID)
            if args.today is None
            else datetime.combine(today, time.min, MADRID)
        )
        _inbox(cfg, now, args.no_go)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
