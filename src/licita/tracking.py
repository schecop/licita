"""What the company does with its tenders: the stage of each, the trash, and why it discards one.

Licita decides discarded / candidate / question (`client_status`); this module records what the
company does next, which is a different thing and never overrides the decision:
- a stage per tender (`nueva` → `interesa` → `preparando` → `presentada` → `ganada` | `perdida`,
  or `no_interesa`), with an append-only history;
- a trash: a tender the company throws away stays restorable for `retention_days`, then it is
  hidden for good (kept in the history, never deleted);
- feedback when it discards one (Pablo, 25 Nov): a reason, optionally a text, and from the
  reason a **suggestion** to change the company profile. A suggestion is never applied on its
  own: the live profile drives the rules and the decision, so only the company accepts it, and
  only then it becomes a fact (source `correction`, with the tender that raised it).

`presentada` and `no_interesa` with their reasons are the future labels (CLAUDE.md): stored,
not used for anything else yet.

Same SQLite file as the tenders and the knowledge; `company_id` on every row.
"""

from __future__ import annotations

import json
import math
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, get_args

from licita.answers import missing_fields
from licita.knowledge import Fact, FactStatus, KnowledgeStore

Stage = Literal["nueva", "interesa", "preparando", "presentada", "ganada", "perdida", "no_interesa"]
STAGES: tuple[str, ...] = get_args(Stage)
Reason = Literal["actividad", "presupuesto", "plazo", "solvencia", "zona", "capacidad", "otro"]
REASONS: tuple[str, ...] = get_args(Reason)
SuggestionStatus = Literal["pending", "accepted", "dismissed"]

SCHEMA = """
create table if not exists tender_state (
    company_id  text not null,
    number      text not null,
    stage       text not null,
    notes       text not null default '',
    trashed_at  text,
    purged_at   text,  -- past the retention: hidden for good, history kept
    updated_at  text not null,
    primary key (company_id, number)
);
create table if not exists tender_events (
    id         integer primary key,
    company_id text not null,
    number     text not null,
    kind       text not null,  -- stage | notes | trash | restore | purge | feedback
    data       text not null,  -- JSON
    at         text not null
);
create index if not exists tender_events_by_tender on tender_events(company_id, number);
create table if not exists profile_suggestions (
    id          integer primary key,
    company_id  text not null,
    number      text not null,  -- the tender whose discard raised it
    reason      text not null,
    key         text not null,  -- the fact key it would change
    value       text not null,  -- JSON: the proposed value for the whole key
    note        text not null,  -- what Licita read, in the company's words
    status      text not null check (status in ('pending', 'accepted', 'dismissed')),
    fact_id     integer,        -- the fact it became, when accepted
    created_at  text not null,
    resolved_at text
);
"""


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class State:
    number: str
    stage: Stage
    notes: str
    trashed_at: datetime | None
    updated_at: datetime | None

    @property
    def trashed(self) -> bool:
        return self.trashed_at is not None

    def expires_at(self, retention_days: int) -> datetime | None:
        return None if self.trashed_at is None else self.trashed_at + timedelta(retention_days)


@dataclass(frozen=True)
class Suggestion:
    id: int
    number: str
    reason: str
    key: str
    value: dict[str, Any]
    note: str
    status: SuggestionStatus
    fact_id: int | None


@dataclass(frozen=True)
class TenderInfo:
    """What a suggestion needs to know about the tender discarded (from its saved analysis)."""

    title: str
    budget_eur: float | None = None
    contract_object: str | None = None
    execution_place: str | None = None


def _round_up(x: float, step: int = 5000) -> int:
    return int(math.ceil(x / step) * step) + (step if x % step == 0 else 0)


def suggest(
    reason: str,
    tender: TenderInfo,
    facts: dict[str, Fact],
    budget_range: tuple[float, float] | None = None,
) -> tuple[str, dict[str, Any], str] | None:
    """The profile change a discard reason points at, as (key, proposed value, note), or None
    when the reason says nothing lasting about the company (time, capacity, solvency, other).

    Solvency is left out on purpose: the rules and the requirement checks already read it, so a
    company discarding for solvency is telling Licita it missed something, a label, not a fact.
    """

    def current(key: str) -> dict[str, Any]:
        f = facts.get(key)
        return dict(f.value) if f is not None else {}

    if reason == "actividad":
        value = current("services.lines")
        value.setdefault("offered", [])
        what = tender.contract_object or tender.title
        not_offered = list(value.get("not_offered") or [])
        if what not in not_offered:
            not_offered.append(what)
        value["not_offered"] = not_offered
        return (
            "services.lines",
            value,
            f"Descartada por estar fuera de la actividad de la empresa. Licita propone añadir a "
            f"«servicios que no presta»: «{what}». El texto puede resumirse antes de aceptar.",
        )
    if (
        reason == "presupuesto"
        and tender.budget_eur
        and (
            budget_range is None
            or tender.budget_eur <= math.sqrt(budget_range[0] * budget_range[1])
        )
    ):
        # a small contract for the company (below the middle of its range, on a log scale): a
        # floor. A large one points at the profile's budget range, edited in the profile itself.
        value = current("commercial.terms")
        floor = _round_up(tender.budget_eur)
        value["min_contract_eur"] = max(floor, int(value.get("min_contract_eur") or 0))
        return (
            "commercial.terms",
            value,
            f"Descartada por presupuesto ({tender.budget_eur:,.0f} €). Licita propone fijar el "
            f"importe mínimo de contrato en {value['min_contract_eur']:,} € (sin IVA).",
        )
    if reason == "zona":
        value = current("delivery.onsite")
        value.setdefault("onsite_provinces", [])
        value.setdefault("full_time_onsite", False)
        where = f" (el pliego pide: {tender.execution_place})" if tender.execution_place else ""
        return (
            "delivery.onsite",
            value,
            f"Descartada por la zona{where}. Conviene revisar en qué provincias se puede dar "
            "servicio presencial y si se acepta presencia diaria.",
        )
    return None


class TrackingStore:
    def __init__(self, path: Path | str, company_id: str, retention_days: int = 30) -> None:
        if isinstance(path, Path):
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)
        self.company = company_id
        self.retention_days = retention_days

    def close(self) -> None:
        self.db.close()

    # --- state ------------------------------------------------------------------------------

    def _event(self, number: str, kind: str, data: dict[str, Any]) -> None:
        self.db.execute(
            "insert into tender_events (company_id, number, kind, data, at) values (?, ?, ?, ?, ?)",
            (self.company, number, kind, json.dumps(data, ensure_ascii=False), _now().isoformat()),
        )

    def _purge(self) -> None:
        """Hide what has been in the trash longer than the retention (history kept)."""
        cutoff = (_now() - timedelta(self.retention_days)).isoformat()
        rows = self.db.execute(
            "select number from tender_state where company_id = ? and trashed_at is not null "
            "and purged_at is null and trashed_at < ?",
            (self.company, cutoff),
        ).fetchall()
        for (number,) in rows:
            self.db.execute(
                "update tender_state set purged_at = ? where company_id = ? and number = ?",
                (_now().isoformat(), self.company, number),
            )
            self._event(number, "purge", {})
        if rows:
            self.db.commit()

    def _row(self, number: str) -> tuple[Any, ...] | None:
        row: tuple[Any, ...] | None = self.db.execute(
            "select number, stage, notes, trashed_at, updated_at, purged_at from tender_state "
            "where company_id = ? and number = ?",
            (self.company, number),
        ).fetchone()
        return row

    @staticmethod
    def _to_state(row: tuple[Any, ...]) -> State:
        return State(
            number=row[0],
            stage=row[1],
            notes=row[2],
            trashed_at=datetime.fromisoformat(row[3]) if row[3] else None,
            updated_at=datetime.fromisoformat(row[4]) if row[4] else None,
        )

    def state(self, number: str) -> State:
        """The tender's state; a tender the company never touched is `nueva`."""
        self._purge()
        row = self._row(number)
        if row is None:
            return State(number, "nueva", "", None, None)
        return self._to_state(row)

    def states(self) -> dict[str, State]:
        """Every tender the company touched, except those purged from the trash."""
        self._purge()
        rows = self.db.execute(
            "select number, stage, notes, trashed_at, updated_at, purged_at from tender_state "
            "where company_id = ?",
            (self.company,),
        ).fetchall()
        return {r[0]: self._to_state(r) for r in rows}

    def purged(self) -> set[str]:
        self._purge()
        rows = self.db.execute(
            "select number from tender_state where company_id = ? and purged_at is not null",
            (self.company,),
        ).fetchall()
        return {r[0] for r in rows}

    def _upsert(self, number: str, **cols: Any) -> State:
        current = self.state(number)
        values = {
            "stage": current.stage,
            "notes": current.notes,
            "trashed_at": current.trashed_at.isoformat() if current.trashed_at else None,
            **cols,
        }
        self.db.execute(
            "insert into tender_state (company_id, number, stage, notes, trashed_at, updated_at) "
            "values (?, ?, ?, ?, ?, ?) on conflict(company_id, number) do update set "
            "stage = excluded.stage, notes = excluded.notes, trashed_at = excluded.trashed_at, "
            "updated_at = excluded.updated_at",
            (
                self.company,
                number,
                values["stage"],
                values["notes"],
                values["trashed_at"],
                _now().isoformat(),
            ),
        )
        self.db.commit()
        return self.state(number)

    def set_stage(self, number: str, stage: str) -> State:
        if stage not in STAGES:
            raise ValueError(f"unknown stage {stage!r}")
        before = self.state(number).stage
        self._event(number, "stage", {"from": before, "to": stage})
        return self._upsert(number, stage=stage)

    def set_notes(self, number: str, notes: str) -> State:
        self._event(number, "notes", {"length": len(notes)})
        return self._upsert(number, notes=notes)

    def trash(self, number: str) -> State:
        if self.state(number).trashed:
            return self.state(number)
        self._event(number, "trash", {})
        return self._upsert(number, trashed_at=_now().isoformat())

    def restore(self, number: str) -> State:
        if not self.state(number).trashed:
            return self.state(number)
        self._event(number, "restore", {})
        return self._upsert(number, trashed_at=None)

    def history(self, number: str) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "select kind, data, at from tender_events where company_id = ? and number = ? "
            "order by id",
            (self.company, number),
        ).fetchall()
        return [{"kind": k, **json.loads(d), "at": at} for k, d, at in rows]

    # --- feedback and suggestions -----------------------------------------------------------

    def feedback(
        self,
        number: str,
        reason: str,
        text: str,
        tender: TenderInfo,
        facts: dict[str, Fact],
        budget_range: tuple[float, float] | None = None,
    ) -> Suggestion | None:
        """The company's reason for discarding a tender: logged (a future label), and turned
        into a pending profile suggestion when the reason points at one."""
        if reason not in REASONS:
            raise ValueError(f"unknown reason {reason!r}")
        self._event(number, "feedback", {"reason": reason, "text": text})
        self.db.commit()
        proposal = suggest(reason, tender, facts, budget_range)
        if proposal is None:
            return None
        key, value, note = proposal
        # one pending suggestion per key: a newer discard replaces the proposal, never stacks
        self.db.execute(
            "update profile_suggestions set status = 'dismissed', resolved_at = ? "
            "where company_id = ? and key = ? and status = 'pending'",
            (_now().isoformat(), self.company, key),
        )
        cur = self.db.execute(
            "insert into profile_suggestions (company_id, number, reason, key, value, note, "
            "status, created_at) values (?, ?, ?, ?, ?, ?, 'pending', ?)",
            (
                self.company,
                number,
                reason,
                key,
                json.dumps(value, ensure_ascii=False),
                note,
                _now().isoformat(),
            ),
        )
        self.db.commit()
        sid = cur.lastrowid
        assert sid is not None
        found = self.suggestion(sid)
        assert found is not None
        return found

    _SUG_COLS = "id, number, reason, key, value, note, status, fact_id"

    def _to_suggestion(self, r: tuple[Any, ...]) -> Suggestion:
        return Suggestion(r[0], r[1], r[2], r[3], json.loads(r[4]), r[5], r[6], r[7])

    def suggestion(self, sid: int) -> Suggestion | None:
        r = self.db.execute(
            f"select {self._SUG_COLS} from profile_suggestions where id = ? and company_id = ?",
            (sid, self.company),
        ).fetchone()
        return None if r is None else self._to_suggestion(r)

    def suggestions(self, status: SuggestionStatus | None = "pending") -> list[Suggestion]:
        sql = f"select {self._SUG_COLS} from profile_suggestions where company_id = ?"
        args: tuple[Any, ...] = (self.company,)
        if status is not None:
            sql, args = sql + " and status = ?", (self.company, status)
        return [self._to_suggestion(r) for r in self.db.execute(sql + " order by id", args)]

    def resolve(
        self,
        sid: int,
        accept: bool,
        ks: KnowledgeStore,
        value: dict[str, Any] | None = None,
        by: str = "web",
    ) -> Suggestion:
        """Accept (optionally with the company's edited value) or dismiss a suggestion. Accepting
        stores the value as the company's current fact for the key; dismissing changes nothing."""
        s = self.suggestion(sid)
        if s is None:
            raise KeyError(sid)
        if s.status != "pending":
            raise ValueError(f"suggestion {sid} is already {s.status}")
        fact_id = None
        if accept:
            final = value if value is not None else s.value
            fk = ks.key(s.key)
            if fk is None:
                raise KeyError(f"unknown fact key {s.key!r}")
            status: FactStatus = (
                "incomplete" if missing_fields(fk.json_schema, final) else "complete"
            )
            fact = ks.add_fact(
                self.company,
                s.key,
                final,
                status=status,
                source="correction",
                origin_tender=s.number,
                answered_by=f"{by} (descarte: {s.reason})",
            )
            fact_id = fact.id
        self.db.execute(
            "update profile_suggestions set status = ?, fact_id = ?, resolved_at = ? where id = ?",
            ("accepted" if accept else "dismissed", fact_id, _now().isoformat(), sid),
        )
        self.db.commit()
        done = self.suggestion(sid)
        assert done is not None
        return done
