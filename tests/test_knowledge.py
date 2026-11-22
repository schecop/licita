"""The company knowledge store keeps the promises of ADR-0004."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from licita.knowledge import KnowledgeStore

CO = "dades-i-codi"
ONSITE: dict[str, Any] = {
    "type": "object",
    "properties": {
        "regions": {"type": "array", "items": {"type": "string"}},
        "max_days_per_week": {"type": "integer"},
        "extra": {"type": "object"},
    },
    "required": ["regions"],
}
QUESTION = "¿En qué provincias puede prestar servicio presencial recurrente?"


@pytest.fixture
def ks() -> Iterator[KnowledgeStore]:
    store = KnowledgeStore(":memory:")
    store.register_key("delivery.onsite", "On-site work the company can staff", ONSITE, QUESTION)
    store.register_key(
        "services.lines",
        "Service lines offered to clients",
        {"type": "object", "properties": {"offered": {"type": "array"}}, "required": ["offered"]},
        "¿Qué líneas de servicio presta a sus clientes y cuáles no?",
    )
    yield store
    store.close()


def test_registering_the_same_key_again_is_a_no_op(ks: KnowledgeStore) -> None:
    again = ks.register_key(
        "delivery.onsite", "On-site work the company can staff", ONSITE, QUESTION
    )
    assert again.version == 1
    assert [k.key for k in ks.fact_keys()] == ["delivery.onsite", "services.lines"]


def test_a_new_field_is_a_new_schema_version_and_old_facts_keep_theirs(ks: KnowledgeStore) -> None:
    old = ks.add_fact(CO, "delivery.onsite", {"regions": ["Barcelona"]}, source="onboarding")
    wider = {**ONSITE, "properties": {**ONSITE["properties"], "notice_hours": {"type": "integer"}}}
    v2 = ks.register_key("delivery.onsite", "On-site work the company can staff", wider, QUESTION)
    assert v2.version == 2
    assert ks.fact(CO, "delivery.onsite") == old  # still valid, under version 1
    assert old.schema_version == 1
    new = ks.add_fact(
        CO, "delivery.onsite", {"regions": ["Barcelona"], "notice_hours": 24}, source="question"
    )
    assert new.schema_version == 2


def test_a_fact_is_superseded_never_overwritten(ks: KnowledgeStore) -> None:
    ks.add_fact(CO, "delivery.onsite", {"regions": ["Barcelona"]}, source="onboarding")
    second = ks.add_fact(
        CO,
        "delivery.onsite",
        {"regions": ["Barcelona", "Girona"]},
        source="question",
        origin_tender="20957352",
        answered_by="pablo",
    )
    assert ks.fact(CO, "delivery.onsite") == second
    assert [f.id for f in ks.facts(CO)] == [second.id]
    history = ks.history(CO, "delivery.onsite")
    assert [f.value["regions"] for f in history] == [["Barcelona"], ["Barcelona", "Girona"]]
    assert history[0].superseded_by == second.id
    assert second.origin_tender == "20957352"


def test_unknown_keys_are_refused(ks: KnowledgeStore) -> None:
    with pytest.raises(KeyError):
        ks.add_fact(CO, "no.such.key", {}, source="manual")
    with pytest.raises(KeyError):
        ks.ask(CO, "no.such.key", "20957352")


def test_a_question_is_asked_once_and_tenders_raise_its_priority(ks: KnowledgeStore) -> None:
    q1 = ks.ask(CO, "delivery.onsite", "20957352")
    q2 = ks.ask(CO, "delivery.onsite", "20913966")
    q3 = ks.ask(CO, "delivery.onsite", "20913966")  # the same tender twice: still one link
    other = ks.ask(CO, "services.lines", "20571167")
    assert q1.id == q2.id == q3.id != other.id
    assert q3.priority == 2 and q3.tenders == ["20913966", "20957352"]
    assert [q.key for q in ks.questions(CO)] == ["delivery.onsite", "services.lines"]


def test_an_incomplete_answer_moves_the_question_to_followup(ks: KnowledgeStore) -> None:
    q = ks.ask(CO, "delivery.onsite", "20957352")
    ks.add_turn(q.id, "licita", QUESTION)
    ks.add_turn(q.id, "company", "Sí, a veces", extracted={}, missing=["regions"])
    assert ks.question(q.id).status == "followup"  # type: ignore[union-attr]
    assert ks.followups(q.id) == 1
    ks.add_turn(q.id, "licita", "¿En qué provincias, concretamente?")
    ks.add_turn(
        q.id,
        "company",
        "Barcelona y Girona",
        extracted={"regions": ["Barcelona", "Girona"]},
        missing=[],
    )
    assert ks.followups(q.id) == 1  # the complete answer is not a follow-up
    assert [t.role for t in ks.turns(q.id)] == ["licita", "company", "licita", "company"]


def test_answering_closes_the_question_and_returns_the_tenders_to_re_decide(
    ks: KnowledgeStore,
) -> None:
    q = ks.ask(CO, "delivery.onsite", "20957352")
    ks.ask(CO, "delivery.onsite", "20913966")
    fact = ks.add_fact(CO, "delivery.onsite", {"regions": ["Barcelona"]}, source="question")
    assert ks.close_question(q.id, fact.id) == ["20913966", "20957352"]
    assert ks.questions(CO) == []
    reopened = ks.ask(CO, "delivery.onsite", "20999999")  # a closed question can be asked anew
    assert reopened.id != q.id


def test_a_decision_keeps_the_facts_it_read_even_after_they_change(ks: KnowledgeStore) -> None:
    used = ks.add_fact(CO, "delivery.onsite", {"regions": ["Barcelona"]}, source="onboarding")
    ks.record_decision("20957352@2026-11-22T10:00", [used.id])
    ks.add_fact(CO, "delivery.onsite", {"regions": ["Barcelona", "Alicante"]}, source="question")
    assert ks.decision_facts("20957352@2026-11-22T10:00") == [ks.history(CO, "delivery.onsite")[0]]


def test_companies_do_not_see_each_other(ks: KnowledgeStore) -> None:
    ks.add_fact(CO, "delivery.onsite", {"regions": ["Barcelona"]}, source="onboarding")
    ks.ask(CO, "services.lines", "20571167")
    assert ks.facts("other-co") == [] and ks.questions("other-co") == []
