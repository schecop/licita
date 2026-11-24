"""Reasons for and against before the verdict (E18, Pablo's idea, in production since 24 Nov)."""

from __future__ import annotations

import asyncio
import json

from licita.decide.decision import client_status, decision_schema, model_decision
from licita.documents.chunk import Chunk
from licita.llm.schema import MAX_UNIONS, union_count
from licita.llm.scripted import ScriptedLLM, say

CHUNK = Chunk("PCAP:p2:0", "PCAP", 2, "suministro, instalación y mantenimiento de un sistema")


def test_the_reasons_come_before_the_verdict() -> None:
    """The model writes the call in schema order: what comes first is what the verdict and the
    confidence are written over."""
    order = list(decision_schema(["tech.stack"], weigh=True)["properties"])
    assert order[:4] == ["a_favor", "en_contra", "decision", "confidence"]
    assert next(iter(decision_schema(["tech.stack"])["properties"])) == "decision"
    schema = decision_schema(["tech.stack"], weigh=True)
    assert {"a_favor", "en_contra", "decision"} <= set(schema["required"])
    assert "needs_info" not in schema["required"]  # optional, as without weigh
    assert union_count(schema) <= MAX_UNIONS


def test_the_reasons_are_read_with_their_kind() -> None:
    body = {
        "a_favor": ["el objeto es desarrollo y mantenimiento de software"],
        "en_contra": [{"razon": "no lista Drupal en su stack", "tipo": "juicio"}],
        "decision": "go",
        "confidence": 0.55,
        "reason": "encaja con dudas",
        "chunk_id": "PCAP:p2:0",
        "quote": "suministro, instalación y mantenimiento de un sistema",
    }
    llm = ScriptedLLM([say("```json\n" + json.dumps(body, ensure_ascii=False) + "\n```")])
    o = asyncio.run(model_decision(llm, "s", "x", {CHUNK.id: CHUNK}, 0.9, mode="json", weigh=True))
    assert o.decision == "go" and o.citation is not None
    assert o.pros == ("el objeto es desarrollo y mantenimiento de software",)
    [con] = o.cons
    assert (con.reason, con.kind, con.proven) == ("no lista Drupal en su stack", "juicio", False)
    assert o.status == "candidate"
    assert client_status("go", "model", 0.55, True, False, 0.9) == "candidate"


PRESENCE = Chunk("PCAP:p4:0", "PCAP", 4, "El servicio se prestará de forma presencial en Madrid.")
CHUNKS = {PRESENCE.id: PRESENCE}


def _evidence(con: dict[str, str], known: set[str], confidence: float = 0.7) -> object:
    body = {
        "a_favor": [],
        "en_contra": [con],
        "decision": "no_go",
        "confidence": confidence,
        "reason": "presencia",
        "chunk_id": PRESENCE.id,
        "quote": "El servicio se prestará de forma presencial en Madrid.",
    }
    llm = ScriptedLLM([say(json.dumps(body, ensure_ascii=False))])
    return asyncio.run(
        model_decision(llm, "s", "x", CHUNKS, 0.9, mode="json", evidence=True, known=known)
    )


def test_a_proven_excluding_requirement_discards_below_the_threshold() -> None:
    """E19: a no-go at 0.70 discards when its excluding requirement cites a clause that checks
    and names a company fact that exists; the confidence is no longer the only way."""
    con = {
        "razon": "presencial en Madrid; la empresa solo cubre Cataluña",
        "tipo": "requisito_excluyente",
        "chunk_id": PRESENCE.id,
        "quote": "se prestará de forma presencial en Madrid",
        "dato_empresa": "delivery.onsite",
    }
    o = _evidence(con, {"delivery.onsite"})
    assert o.proven and o.status == "discarded"  # type: ignore[attr-defined]
    # each proof missing keeps it a candidate
    assert _evidence(con, set()).status == "candidate"  # type: ignore[attr-defined]
    bad_quote = con | {"quote": "se prestará en Valencia"}
    assert _evidence(bad_quote, {"delivery.onsite"}).status == "candidate"  # type: ignore[attr-defined]
    judgement = con | {"tipo": "juicio"}
    assert _evidence(judgement, {"delivery.onsite"}).status == "candidate"  # type: ignore[attr-defined]


def test_the_evidence_schema_names_only_catalogue_keys() -> None:
    schema = decision_schema(["delivery.onsite"], evidence=True)
    item = schema["properties"]["en_contra"]["items"]
    assert item["properties"]["dato_empresa"]["enum"] == ["delivery.onsite", ""]
    assert set(item["required"]) == {"razon", "tipo", "chunk_id", "quote", "dato_empresa"}
    assert list(schema["properties"])[:3] == ["a_favor", "en_contra", "decision"]
    assert union_count(schema) <= MAX_UNIONS
