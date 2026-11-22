"""What Licita knows about a company: versioned facts that grow as tenders are resolved (ADR-0004).

Four ideas, each a table or two:
- the taxonomy is data: `fact_keys` holds each key with a version and a JSON schema, so adding a
  field is a new schema version, never a migration;
- facts are never overwritten: a new answer supersedes the current fact and history stays;
- a question is per company and key, asked once: a second tender that needs the same fact is
  linked to the open question, which raises its priority;
- every decision records the facts it used, so it can be reproduced, and a later correction
  can be traced to the fact that was missing or wrong.

Same SQLite file as the tenders; `company_id` on every row from day one (multi-client later).
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

FactStatus = Literal["complete", "incomplete", "stale"]
FactSource = Literal["onboarding", "question", "correction", "manual"]
FactKind = Literal["capability", "preference"]
QuestionStatus = Literal["open", "followup", "answered", "abandoned"]
Role = Literal["licita", "company"]

SCHEMA = """
create table if not exists fact_keys (
    key               text not null,
    version           integer not null,
    description       text not null,
    json_schema       text not null,
    question_template text not null,  -- generic: never names a tender
    kind              text not null check (kind in ('capability', 'preference')),
    created_at        text not null,
    primary key (key, version)
);
create table if not exists company_facts (
    id             integer primary key,
    company_id     text not null,
    key            text not null,
    schema_version integer not null,
    value          text not null,  -- JSON, valid against fact_keys(key, schema_version)
    status         text not null check (status in ('complete', 'incomplete', 'stale')),
    source         text not null
                   check (source in ('onboarding', 'question', 'correction', 'manual')),
    origin_tender  text,           -- the tender whose decision raised it, if any
    answered_by    text,
    answered_at    text not null,
    valid_until    text,
    superseded_by  integer references company_facts(id),
    foreign key (key, schema_version) references fact_keys(key, version)
);
create index if not exists company_facts_current
    on company_facts(company_id, key) where superseded_by is null;
create table if not exists open_questions (
    id         integer primary key,
    company_id text not null,
    key        text not null,
    status     text not null check (status in ('open', 'followup', 'answered', 'abandoned')),
    priority   integer not null default 0,
    fact_id    integer references company_facts(id),  -- the fact the answer became
    created_at text not null
);
-- at most one live question per company and key: that is what "asked once" means
create unique index if not exists open_questions_live
    on open_questions(company_id, key) where status in ('open', 'followup');
create table if not exists question_turns (
    question_id integer not null references open_questions(id),
    turn        integer not null,
    role        text not null check (role in ('licita', 'company')),
    text        text not null,
    extracted   text,  -- JSON: the value read from a company answer
    missing     text,  -- JSON list: required sub-fields still missing after this answer
    at          text not null,
    primary key (question_id, turn)
);
create table if not exists question_tenders (
    question_id integer not null references open_questions(id),
    tender_id   text not null,
    primary key (question_id, tender_id)
);
create table if not exists decision_facts (
    decision_id text not null,  -- e.g. "<tender>@<analysis timestamp>"
    fact_id     integer not null references company_facts(id),
    primary key (decision_id, fact_id)
);
"""


class _Row(BaseModel):
    model_config = ConfigDict(frozen=True)


class FactKey(_Row):
    key: str
    version: int
    description: str
    json_schema: dict[str, Any]
    question_template: str
    kind: FactKind


class Fact(_Row):
    id: int
    company_id: str
    key: str
    schema_version: int
    value: dict[str, Any]
    status: FactStatus
    source: FactSource
    origin_tender: str | None
    answered_by: str | None
    answered_at: datetime
    valid_until: date | None
    superseded_by: int | None


class Question(_Row):
    id: int
    company_id: str
    key: str
    status: QuestionStatus
    priority: int
    fact_id: int | None
    tenders: list[str]


class Turn(_Row):
    turn: int
    role: Role
    text: str
    extracted: dict[str, Any] | None
    missing: list[str] | None


def _now() -> str:
    return datetime.now(UTC).isoformat()


class KnowledgeStore:
    def __init__(self, path: Path | str) -> None:
        if isinstance(path, Path):
            path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute("pragma foreign_keys = on")
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    # --- taxonomy ---------------------------------------------------------------------------

    def register_key(
        self,
        key: str,
        description: str,
        json_schema: dict[str, Any],
        question_template: str,
        kind: FactKind = "capability",
    ) -> FactKey:
        """Add a key, or a new version of it if anything changed. Registering the same
        definition again is a no-op, so the seed taxonomy can be loaded on every start."""
        current = self.key(key)
        if current is not None and (
            current.description,
            current.json_schema,
            current.question_template,
            current.kind,
        ) == (description, json_schema, question_template, kind):
            return current
        version = 1 if current is None else current.version + 1
        self.db.execute(
            "insert into fact_keys values (?, ?, ?, ?, ?, ?, ?)",
            (key, version, description, json.dumps(json_schema), question_template, kind, _now()),
        )
        self.db.commit()
        return FactKey(
            key=key,
            version=version,
            description=description,
            json_schema=json_schema,
            question_template=question_template,
            kind=kind,
        )

    def key(self, key: str, version: int | None = None) -> FactKey | None:
        """A key at a version, or its latest version."""
        sql = "select key, version, description, json_schema, question_template, kind "
        sql += "from fact_keys where key = ?"
        args: tuple[Any, ...] = (key,)
        if version is not None:
            sql, args = sql + " and version = ?", (key, version)
        row = self.db.execute(sql + " order by version desc limit 1", args).fetchone()
        if row is None:
            return None
        return FactKey(
            key=row[0],
            version=row[1],
            description=row[2],
            json_schema=json.loads(row[3]),
            question_template=row[4],
            kind=row[5],
        )

    def fact_keys(self) -> list[FactKey]:
        """The latest version of every key."""
        names = [r[0] for r in self.db.execute("select distinct key from fact_keys order by key")]
        return [k for n in names if (k := self.key(n)) is not None]

    # --- facts ------------------------------------------------------------------------------

    def add_fact(
        self,
        company_id: str,
        key: str,
        value: dict[str, Any],
        *,
        status: FactStatus = "complete",
        source: FactSource,
        origin_tender: str | None = None,
        answered_by: str | None = None,
        valid_until: date | None = None,
        schema_version: int | None = None,
    ) -> Fact:
        """Store a fact under the key's latest schema (or the version given), superseding
        the company's current fact for that key. Validation against the schema is the
        caller's job (the answer loop): this layer only keeps history straight."""
        fk = self.key(key, schema_version)
        if fk is None:
            raise KeyError(f"unknown fact key {key!r} (version {schema_version})")
        previous = self.fact(company_id, key)
        cur = self.db.execute(
            "insert into company_facts (company_id, key, schema_version, value, status, source, "
            "origin_tender, answered_by, answered_at, valid_until) "
            "values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                company_id,
                key,
                fk.version,
                json.dumps(value, ensure_ascii=False),
                status,
                source,
                origin_tender,
                answered_by,
                _now(),
                valid_until.isoformat() if valid_until else None,
            ),
        )
        fact_id = cur.lastrowid
        assert fact_id is not None
        if previous is not None:
            self.db.execute(
                "update company_facts set superseded_by = ? where id = ?", (fact_id, previous.id)
            )
        self.db.commit()
        new = self._fact_by_id(fact_id)
        assert new is not None
        return new

    _FACT_COLS = (
        "id, company_id, key, schema_version, value, status, source, origin_tender, "
        "answered_by, answered_at, valid_until, superseded_by"
    )

    def _to_fact(self, row: tuple[Any, ...]) -> Fact:
        return Fact(
            id=row[0],
            company_id=row[1],
            key=row[2],
            schema_version=row[3],
            value=json.loads(row[4]),
            status=row[5],
            source=row[6],
            origin_tender=row[7],
            answered_by=row[8],
            answered_at=datetime.fromisoformat(row[9]),
            valid_until=date.fromisoformat(row[10]) if row[10] else None,
            superseded_by=row[11],
        )

    def _fact_by_id(self, fact_id: int) -> Fact | None:
        row = self.db.execute(
            f"select {self._FACT_COLS} from company_facts where id = ?", (fact_id,)
        ).fetchone()
        return None if row is None else self._to_fact(row)

    def fact(self, company_id: str, key: str) -> Fact | None:
        """The company's current fact for a key (none superseded it)."""
        row = self.db.execute(
            f"select {self._FACT_COLS} from company_facts "
            "where company_id = ? and key = ? and superseded_by is null",
            (company_id, key),
        ).fetchone()
        return None if row is None else self._to_fact(row)

    def facts(self, company_id: str) -> list[Fact]:
        """Every current fact of the company: what the decision reads."""
        rows = self.db.execute(
            f"select {self._FACT_COLS} from company_facts "
            "where company_id = ? and superseded_by is null order by key",
            (company_id,),
        ).fetchall()
        return [self._to_fact(r) for r in rows]

    def history(self, company_id: str, key: str) -> list[Fact]:
        """Every fact ever stored for a key, oldest first."""
        rows = self.db.execute(
            f"select {self._FACT_COLS} from company_facts "
            "where company_id = ? and key = ? order by id",
            (company_id, key),
        ).fetchall()
        return [self._to_fact(r) for r in rows]

    # --- questions --------------------------------------------------------------------------

    def ask(self, company_id: str, key: str, tender_id: str) -> Question:
        """A decision needs this fact: open a question, or link the tender to the live one
        for the same key (asked once). Priority = tenders waiting on it."""
        if self.key(key) is None:
            raise KeyError(f"unknown fact key {key!r}")
        row = self.db.execute(
            "select id from open_questions where company_id = ? and key = ? "
            "and status in ('open', 'followup')",
            (company_id, key),
        ).fetchone()
        if row is None:
            cur = self.db.execute(
                "insert into open_questions (company_id, key, status, created_at) "
                "values (?, ?, 'open', ?)",
                (company_id, key, _now()),
            )
            qid = cur.lastrowid
            assert qid is not None
        else:
            qid = row[0]
        self.db.execute("insert or ignore into question_tenders values (?, ?)", (qid, tender_id))
        self.db.execute(
            "update open_questions set priority = "
            "(select count(*) from question_tenders where question_id = ?) where id = ?",
            (qid, qid),
        )
        self.db.commit()
        q = self.question(qid)
        assert q is not None
        return q

    def question(self, question_id: int) -> Question | None:
        row = self.db.execute(
            "select id, company_id, key, status, priority, fact_id from open_questions "
            "where id = ?",
            (question_id,),
        ).fetchone()
        if row is None:
            return None
        tenders = [
            r[0]
            for r in self.db.execute(
                "select tender_id from question_tenders where question_id = ? order by tender_id",
                (question_id,),
            )
        ]
        return Question(
            id=row[0],
            company_id=row[1],
            key=row[2],
            status=row[3],
            priority=row[4],
            fact_id=row[5],
            tenders=tenders,
        )

    def questions(self, company_id: str, live_only: bool = True) -> list[Question]:
        """The question queue, most tenders waiting first."""
        sql = "select id from open_questions where company_id = ?"
        if live_only:
            sql += " and status in ('open', 'followup')"
        ids = [r[0] for r in self.db.execute(sql + " order by priority desc, id", (company_id,))]
        return [q for i in ids if (q := self.question(i)) is not None]

    def add_turn(
        self,
        question_id: int,
        role: Role,
        text: str,
        *,
        extracted: dict[str, Any] | None = None,
        missing: list[str] | None = None,
    ) -> Turn:
        """One message of the question's conversation. A company answer with something still
        missing moves the question to `followup`."""
        (n,) = self.db.execute(
            "select count(*) from question_turns where question_id = ?", (question_id,)
        ).fetchone()
        self.db.execute(
            "insert into question_turns values (?, ?, ?, ?, ?, ?, ?)",
            (
                question_id,
                n + 1,
                role,
                text,
                None if extracted is None else json.dumps(extracted, ensure_ascii=False),
                None if missing is None else json.dumps(missing, ensure_ascii=False),
                _now(),
            ),
        )
        if role == "company" and missing:
            self.db.execute(
                "update open_questions set status = 'followup' where id = ?", (question_id,)
            )
        self.db.commit()
        return Turn(turn=n + 1, role=role, text=text, extracted=extracted, missing=missing)

    def turns(self, question_id: int) -> list[Turn]:
        rows = self.db.execute(
            "select turn, role, text, extracted, missing from question_turns "
            "where question_id = ? order by turn",
            (question_id,),
        ).fetchall()
        return [
            Turn(
                turn=r[0],
                role=r[1],
                text=r[2],
                extracted=json.loads(r[3]) if r[3] else None,
                missing=json.loads(r[4]) if r[4] else None,
            )
            for r in rows
        ]

    def followups(self, question_id: int) -> int:
        """Company answers that still left something missing."""
        return sum(1 for t in self.turns(question_id) if t.role == "company" and t.missing)

    def close_question(
        self,
        question_id: int,
        fact_id: int,
        status: Literal["answered", "abandoned"] = "answered",
    ) -> list[str]:
        """The answer became a fact: close the question; return the tenders to re-decide.
        `abandoned`: the follow-ups ran out and the fact is incomplete, for a person to see."""
        self.db.execute(
            "update open_questions set status = ?, fact_id = ? where id = ?",
            (status, fact_id, question_id),
        )
        self.db.commit()
        q = self.question(question_id)
        assert q is not None
        return q.tenders

    # --- decisions --------------------------------------------------------------------------

    def record_decision(self, decision_id: str, fact_ids: list[int]) -> None:
        """The facts a decision read: for reproducing it, for labels, for later corrections."""
        self.db.executemany(
            "insert or ignore into decision_facts values (?, ?)",
            [(decision_id, f) for f in fact_ids],
        )
        self.db.commit()

    def decision_facts(self, decision_id: str) -> list[Fact]:
        ids = [
            r[0]
            for r in self.db.execute(
                "select fact_id from decision_facts where decision_id = ? order by fact_id",
                (decision_id,),
            )
        ]
        return [f for i in ids if (f := self._fact_by_id(i)) is not None]
