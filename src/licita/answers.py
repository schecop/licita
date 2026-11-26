"""Asking the company, and turning its answers into facts only when they are complete (ADR-0004).

    open_question(ks, company, key, tender)  -> the question, with Licita's first turn
    await answer(ks, llm, question_id, text) -> Saved | FollowUp | Incomplete

An answer goes through two steps that never mix:
1. a cheap model reads the free-text answer (and the conversation so far) into a value for the
   key's schema; it is shown the schema WITHOUT `required`, so it has no reason to invent a
   field the company did not state;
2. code validates the value against the full schema (jsonschema). If it is complete, it becomes
   a fact and the question closes, returning the tenders to re-decide. If not, Licita asks back
   for what is missing only, in the words of each field's `description`: no model call needed.
After `max_followups` incomplete answers the fact is stored as `incomplete` with what there is
and the question is closed as `abandoned`, for a person to look at.

The model proposes, code decides: the same split as for citations (ADR-0001).
"""

from __future__ import annotations

import copy
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from licita.config import AppConfig
from licita.knowledge import Fact, FactKey, FactStatus, KnowledgeStore
from licita.llm.base import LLMClient, ToolSpec, UserMessage
from licita.profile import SOLVENCY_KEY, CompanyProfile, solvency_seed

TOOL = "record_fact"
PROMPT = Path("prompts/fact_extraction.md")


# --- taxonomy -------------------------------------------------------------------------------


def load_taxonomy(ks: KnowledgeStore, path: Path) -> list[FactKey]:
    """Register every key of the seed taxonomy (a no-op for unchanged keys)."""
    seed = yaml.safe_load(path.read_text("utf-8"))
    return [
        ks.register_key(key, d["description"], d["schema"], d["question"], d["kind"])
        for key, d in seed.items()
    ]


def seed_facts(
    ks: KnowledgeStore, company_id: str, facts: dict[str, dict[str, Any]], answered_by: str
) -> list[Fact]:
    """Onboarding: store the facts a company gave up front, once. A key that already has a
    fact is left alone, so re-running the seed never overwrites what was learned later."""
    stored = []
    for key, value in facts.items():
        if ks.fact(company_id, key) is not None:
            continue
        fk = ks.key(key)
        if fk is None:
            raise KeyError(f"onboarding fact for unknown key {key!r}")
        status: FactStatus = "incomplete" if missing_fields(fk.json_schema, value) else "complete"
        stored.append(
            ks.add_fact(
                company_id, key, value, status=status, source="onboarding", answered_by=answered_by
            )
        )
    return stored


def open_knowledge(cfg: AppConfig, profile: CompanyProfile) -> KnowledgeStore:
    """The company knowledge, with the seed taxonomy and the onboarding facts loaded (both are
    no-ops once done: unchanged keys are not re-versioned, learned facts never overwritten).
    The one way to open it, for the command line and the API alike."""
    ks = KnowledgeStore(cfg.placsp.db_path)
    load_taxonomy(ks, cfg.knowledge.taxonomy_path)
    seed = {SOLVENCY_KEY: solvency_seed(profile), **profile.knowledge}
    seed_facts(ks, cfg.knowledge.company_id, seed, answered_by="onboarding")
    return ks


# --- validation -----------------------------------------------------------------------------


def without_required(schema: dict[str, Any]) -> dict[str, Any]:
    """The schema the model sees: same shape, nothing marked required (recursively)."""
    out = copy.deepcopy(schema)

    def strip(node: Any) -> None:
        if isinstance(node, dict):
            node.pop("required", None)
            for v in node.values():
                strip(v)
        elif isinstance(node, list):
            for v in node:
                strip(v)

    strip(out)
    return out


def _at(schema: dict[str, Any], path: list[str | int]) -> dict[str, Any]:
    """The sub-schema at a path of the instance (property names and list indices)."""
    node = schema
    for step in path:
        node = node["items"] if isinstance(step, int) else node["properties"][step]
    return node


def missing_fields(schema: dict[str, Any], value: dict[str, Any]) -> list[str]:
    """What is missing or wrong in a value, as paths ("onsite_provinces",
    "projects.0.annual_eur"); empty when the value is complete."""
    found: list[str] = []
    for error in Draft202012Validator(schema).iter_errors(value):
        base = [*error.absolute_path]
        if error.validator == "required":
            present = error.instance.keys() if isinstance(error.instance, dict) else ()
            found += [
                ".".join(str(p) for p in [*base, name])
                for name in error.validator_value
                if name not in present
            ]
        else:  # wrong type or value: ask for it again
            found.append(".".join(str(p) for p in base) or "(valor)")
    return sorted(set(found))


def _describe(schema: dict[str, Any], dotted: str, value: dict[str, Any]) -> str:
    path: list[str | int] = [int(p) if p.isdigit() else p for p in dotted.split(".")]
    try:
        node = _at(schema, path)
    except (KeyError, TypeError):
        return dotted
    text = str(node.get("description", path[-1]))
    cut = next((i for i, p in enumerate(path) if isinstance(p, int)), None)
    if cut is None:
        return text
    # an item of a list: name it with the company's own words (its first text field)
    item: Any = value
    for step in path[: cut + 1]:
        try:
            item = item[step]
        except (KeyError, IndexError, TypeError):
            item = None
            break
    label = (
        next((v for v in item.values() if isinstance(v, str)), None)
        if isinstance(item, dict)
        else None
    )
    return f"{text} de «{label}»" if label else f"{text} (elemento {path[cut] + 1})"  # type: ignore[operator]


def followup_text(schema: dict[str, Any], missing: list[str], value: dict[str, Any]) -> str:
    """Ask back for what is missing only, in the words of the schema and of the company."""
    asks = [_describe(schema, m, value) for m in missing]
    if len(asks) == 1:
        return f"Gracias. Para completarlo, ¿podría indicar {asks[0]}?"
    listed = "; ".join(asks[:-1]) + f" y {asks[-1]}"
    return f"Gracias. Para completarlo, ¿podría indicar {listed}?"


# --- the loop -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Saved:
    fact: Fact
    tenders: list[str]  # waiting on this fact: re-decide them


@dataclass(frozen=True)
class FollowUp:
    question: str
    missing: list[str]


@dataclass(frozen=True)
class Incomplete:
    fact: Fact
    missing: list[str]
    tenders: list[str]


Outcome = Saved | FollowUp | Incomplete


def open_question(ks: KnowledgeStore, company_id: str, key: str, tender_id: str) -> int:
    """A decision needs this fact: ask it (once), with the generic question as first turn."""
    q = ks.ask(company_id, key, tender_id)
    if not ks.turns(q.id):
        fk = ks.key(key)
        assert fk is not None
        ks.add_turn(q.id, "licita", fk.question_template)
    return q.id


def _request(fk: FactKey, known: dict[str, Any], turns: Sequence[tuple[str, str]]) -> str:
    conversation = "\n".join(
        f"{'Licita' if role == 'licita' else 'Empresa'}: {text}" for role, text in turns
    )
    return (
        f"Tema: {fk.key}. {fk.description}\n\n"
        f"Lo que ya sabemos:\n{json.dumps(known, ensure_ascii=False) if known else '(nada)'}\n\n"
        f"Conversación:\n{conversation}"
    )


class ReadingFailed(RuntimeError):
    """The model could not read the answer (cut, no tool call, broken arguments). Licita's
    failure, not the company's: nothing is stored and no follow-up is spent."""


async def read_answer(
    llm: LLMClient,
    system: str,
    fk: FactKey,
    known: dict[str, Any],
    turns: Sequence[tuple[str, str]],
    max_tokens: int = 4096,
) -> dict[str, Any]:
    """The model's reading of the conversation ({} = it read nothing stated in it)."""
    response = await llm.complete(
        system=system,
        messages=[UserMessage(_request(fk, known, turns))],
        tools=[
            ToolSpec(
                TOOL, f"Registra lo que sabemos de {fk.key}.", without_required(fk.json_schema)
            )
        ],
        max_tokens=max_tokens,
    )
    call = next((c for c in response.tool_calls if c.name == TOOL), None)
    if response.stop == "max_tokens":
        raise ReadingFailed(f"the reading was cut at {max_tokens} tokens")
    if call is None or call.bad_arguments:
        raise ReadingFailed("the model returned no usable reading")
    return dict(call.arguments)


async def answer(
    ks: KnowledgeStore,
    llm: LLMClient,
    question_id: int,
    text: str,
    *,
    answered_by: str,
    max_followups: int = 3,
    system: str | None = None,
    max_tokens: int = 4096,
) -> Outcome:
    """Raises ReadingFailed, before storing anything, if the model could not read the answer."""
    q = ks.question(question_id)
    if q is None or q.status not in ("open", "followup"):
        raise ValueError(f"question {question_id} is not open")
    fk = ks.key(q.key)
    assert fk is not None
    previous = ks.turns(question_id)
    # a key asked again (a decision needed more detail) starts from the current fact: the
    # answer adds to it or corrects it, the company does not repeat what it already said
    current = ks.fact(q.company_id, q.key)
    known: dict[str, Any] = dict(current.value) if current else {}
    for t in previous:  # what earlier answers already established
        if t.role == "company" and t.extracted:
            known = {**known, **t.extracted}
    turns = [(t.role, t.text) for t in previous] + [("company", text)]
    read = await read_answer(llm, system or PROMPT.read_text("utf-8"), fk, known, turns, max_tokens)
    value = {**known, **read}
    missing = missing_fields(fk.json_schema, value)
    ks.add_turn(question_id, "company", text, extracted=value, missing=missing)
    origin = q.tenders[0] if q.tenders else None

    if not missing:
        fact = ks.add_fact(
            q.company_id,
            q.key,
            value,
            source="question",
            origin_tender=origin,
            answered_by=answered_by,
        )
        return Saved(fact, ks.close_question(question_id, fact.id))

    if ks.followups(question_id) > max_followups:
        fact = ks.add_fact(
            q.company_id,
            q.key,
            value,
            status="incomplete",
            source="question",
            origin_tender=origin,
            answered_by=answered_by,
        )
        tenders = ks.close_question(question_id, fact.id, status="abandoned")
        return Incomplete(fact, missing, tenders)

    ask = followup_text(fk.json_schema, missing, value)
    ks.add_turn(question_id, "licita", ask)
    return FollowUp(ask, missing)
