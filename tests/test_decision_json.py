"""The decision in JSON mode (models whose tool calls need another API, e.g. GPT-6.1 Terra)."""

from __future__ import annotations

import asyncio
import json

from licita.decide.decision import model_decision
from licita.documents.chunk import Chunk
from licita.llm.scripted import ScriptedLLM, say

CHUNK = Chunk("PCAP:p2:0", "PCAP", 2, "No se exige clasificación empresarial.")


def _decide(reply: str) -> tuple[object, ScriptedLLM]:
    llm = ScriptedLLM([say(reply)])
    o = asyncio.run(model_decision(llm, "s", "Licitación: x", {CHUNK.id: CHUNK}, 0.9, mode="json"))
    return o, llm


def test_a_json_reply_is_read_and_its_quote_checked() -> None:
    body = {
        "decision": "go",
        "confidence": 0.95,
        "reason": "encaja",
        "chunk_id": "PCAP:p2:0",
        "quote": "No se exige clasificación empresarial.",
    }
    o, llm = _decide("Aquí va:\n" + json.dumps(body, ensure_ascii=False) + "\nFin.")
    assert (o.decision, o.route, o.citation is not None) == ("go", "auto", True)  # type: ignore[attr-defined]
    req = llm.requests[0]
    assert req.tools == [] and "Responde solo con un objeto JSON" in req.messages[0].content  # type: ignore[union-attr]


def test_a_reply_with_no_json_is_no_decision() -> None:
    o, _ = _decide("Creo que sí conviene presentarse.")
    assert (o.decision, o.route) == (None, "review")  # type: ignore[attr-defined]
