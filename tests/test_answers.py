"""The answer loop: the model reads, code decides when an answer is complete (ADR-0004)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from licita.answers import (
    FollowUp,
    Incomplete,
    ReadingFailed,
    Saved,
    answer,
    load_taxonomy,
    missing_fields,
    open_question,
    seed_facts,
    without_required,
)
from licita.knowledge import KnowledgeStore
from licita.llm.base import AssistantMessage, LLMResponse
from licita.llm.scripted import ScriptedLLM, call

TAXONOMY = Path(__file__).parents[1] / "data" / "company" / "taxonomy.yaml"
CO = "dades-i-codi"


@pytest.fixture
def ks() -> Iterator[KnowledgeStore]:
    store = KnowledgeStore(":memory:")
    load_taxonomy(store, TAXONOMY)
    yield store
    store.close()


def _answer(ks: KnowledgeStore, llm: ScriptedLLM, qid: int, text: str) -> Any:
    return asyncio.run(answer(ks, llm, qid, text, answered_by="pablo", system="sistema"))


def test_the_seed_taxonomy_loads_once_and_every_required_field_can_be_asked(
    ks: KnowledgeStore,
) -> None:
    assert len(load_taxonomy(ks, TAXONOMY)) == 9  # + finance.solvency (24 Nov)
    assert all(k.version == 1 for k in ks.fact_keys())  # reloading changed nothing
    for k in ks.fact_keys():
        props = k.json_schema["properties"]
        assert "extra" in props, k.key
        for name in k.json_schema["required"]:  # a follow-up quotes this description
            assert props[name].get("description"), f"{k.key}.{name}"
        assert "licitación" not in k.question_template.lower()  # generic: names no tender


def test_the_model_never_sees_what_is_required(ks: KnowledgeStore) -> None:
    schema = ks.key("track_record.projects").json_schema  # type: ignore[union-attr]
    shown = without_required(schema)
    assert "required" not in shown and "required" not in shown["properties"]["projects"]["items"]
    assert "required" in schema  # the stored schema is untouched


def test_a_complete_answer_becomes_a_fact_and_frees_the_waiting_tenders(
    ks: KnowledgeStore,
) -> None:
    qid = open_question(ks, CO, "delivery.onsite", "20957352")
    open_question(ks, CO, "delivery.onsite", "20913966")
    assert len(ks.turns(qid)) == 1  # the generic question, once
    llm = ScriptedLLM(
        [call("record_fact", onsite_provinces=["Barcelona", "Girona"], full_time_onsite=False)]
    )
    out = _answer(ks, llm, qid, "Solo Barcelona y Girona, y nunca a jornada completa.")
    assert isinstance(out, Saved)
    assert out.tenders == ["20913966", "20957352"]
    assert out.fact.value == {
        "onsite_provinces": ["Barcelona", "Girona"],
        "full_time_onsite": False,
    }
    assert out.fact.source == "question" and out.fact.answered_by == "pablo"
    assert ks.fact(CO, "delivery.onsite") == out.fact
    tool = llm.requests[0].tools[0]
    assert "required" not in tool.input_schema
    assert "Solo Barcelona y Girona" in llm.requests[0].messages[0].content  # type: ignore[union-attr]


def test_an_incomplete_answer_asks_back_only_for_what_is_missing(ks: KnowledgeStore) -> None:
    qid = open_question(ks, CO, "delivery.onsite", "20957352")
    llm = ScriptedLLM(
        [
            call("record_fact", onsite_provinces=["Barcelona"]),
            call("record_fact", full_time_onsite=True),  # the 2nd reading adds only the new part
        ]
    )
    first = _answer(ks, llm, qid, "Trabajamos presencialmente en Barcelona.")
    assert isinstance(first, FollowUp)
    assert first.missing == ["full_time_onsite"]
    assert "jornada completa" in first.question and "provincias" not in first.question
    assert ks.question(qid).status == "followup"  # type: ignore[union-attr]
    second = _answer(ks, llm, qid, "Sí, aceptamos jornada completa.")
    assert isinstance(second, Saved)
    assert second.fact.value == {"onsite_provinces": ["Barcelona"], "full_time_onsite": True}
    # the model was shown what the first answer had established
    assert '"onsite_provinces": ["Barcelona"]' in llm.requests[1].messages[0].content  # type: ignore[union-attr]


def test_a_missing_field_inside_a_list_item_is_named_with_its_position(
    ks: KnowledgeStore,
) -> None:
    qid = open_question(ks, CO, "track_record.projects", "20836815")
    llm = ScriptedLLM(
        [
            call(
                "record_fact",
                projects=[{"type": "plataforma de datos", "client": "public", "year": 2025}],
            )
        ]
    )
    out = _answer(ks, llm, qid, "Una plataforma de datos para un ayuntamiento en 2025.")
    assert isinstance(out, FollowUp)
    assert out.missing == ["projects.0.annual_eur"]
    assert "el importe anual sin IVA de «plataforma de datos»" in out.question


def test_a_wrong_type_is_asked_again(ks: KnowledgeStore) -> None:
    schema = ks.key("commercial.terms").json_schema  # type: ignore[union-attr]
    assert missing_fields(schema, {"min_hourly_rate_eur": "barato", "min_contract_eur": 20000}) == [
        "min_hourly_rate_eur"
    ]


def test_after_the_last_follow_up_the_fact_is_stored_incomplete_for_a_person(
    ks: KnowledgeStore,
) -> None:
    qid = open_question(ks, CO, "delivery.onsite", "20957352")
    llm = ScriptedLLM([call("record_fact", onsite_provinces=["Barcelona"])] * 4)
    outcomes = [_answer(ks, llm, qid, f"respuesta vaga {i}") for i in range(4)]
    assert [type(o).__name__ for o in outcomes] == [
        "FollowUp",
        "FollowUp",
        "FollowUp",
        "Incomplete",
    ]
    last = outcomes[-1]
    assert isinstance(last, Incomplete)
    assert last.fact.status == "incomplete" and last.missing == ["full_time_onsite"]
    assert ks.question(qid).status == "abandoned"  # type: ignore[union-attr]
    with pytest.raises(ValueError):
        _answer(ks, llm, qid, "otra más")


@pytest.mark.parametrize(
    "reply",
    [
        LLMResponse(AssistantMessage("", provider="scripted"), stop="max_tokens"),
        LLMResponse(AssistantMessage("no sé", provider="scripted"), stop="end"),  # no tool call
    ],
)
def test_a_failed_reading_stores_nothing_and_spends_no_follow_up(
    ks: KnowledgeStore, reply: LLMResponse
) -> None:
    # 22 Nov: a reading cut at 1,024 tokens was stored as the company's answer, cost it one of
    # its follow-ups and asked it back for everything it had just said
    qid = open_question(ks, CO, "commercial.terms", "20957910")
    with pytest.raises(ReadingFailed):
        _answer(ks, ScriptedLLM([reply]), qid, "Nunca por debajo de 45 € la hora.")
    assert len(ks.turns(qid)) == 1 and ks.followups(qid) == 0
    assert ks.question(qid).status == "open"  # type: ignore[union-attr]
    assert ks.fact(CO, "commercial.terms") is None


def test_a_reading_with_nothing_stated_is_a_follow_up(ks: KnowledgeStore) -> None:
    qid = open_question(ks, CO, "commercial.terms", "20957910")
    out = _answer(ks, ScriptedLLM([call("record_fact")]), qid, "Depende del proyecto.")
    assert isinstance(out, FollowUp)
    assert out.missing == ["min_contract_eur", "min_hourly_rate_eur"]


def test_onboarding_never_overwrites_what_was_learned_later(ks: KnowledgeStore) -> None:
    seed = {"tech.stack": {"languages_frameworks": ["Python", "SQL"], "platforms": ["AWS"]}}
    [first] = seed_facts(ks, CO, seed, answered_by="onboarding")
    assert first.status == "complete" and first.source == "onboarding"
    learned = ks.add_fact(
        CO,
        "tech.stack",
        {"languages_frameworks": ["Python", "Java"], "platforms": ["AWS"]},
        source="question",
    )
    assert seed_facts(ks, CO, seed, answered_by="onboarding") == []
    assert ks.fact(CO, "tech.stack") == learned
    [partial] = seed_facts(ks, CO, {"services.lines": {"offered": ["datos"]}}, "onboarding")
    assert partial.status == "incomplete"  # not_offered unknown: a question later will ask it


def test_a_key_asked_again_starts_from_the_current_fact(ks: KnowledgeStore) -> None:
    ks.add_fact(
        CO,
        "services.lines",
        {"offered": ["datos"], "not_offered": ["reventa de licencias"]},
        source="question",
    )
    qid = open_question(ks, CO, "services.lines", "20935452")
    llm = ScriptedLLM([call("record_fact", extra={"soporte_saas_terceros": "no"})])
    out = _answer(ks, llm, qid, "No damos soporte de plataformas SaaS de terceros.")
    assert isinstance(out, Saved)  # complete at once: nothing to repeat
    assert out.fact.value["offered"] == ["datos"]
    assert out.fact.value["extra"] == {"soporte_saas_terceros": "no"}
    assert '"reventa de licencias"' in llm.requests[0].messages[0].content  # type: ignore[union-attr]
