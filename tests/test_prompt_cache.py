"""Prompt caching over a shared context (audit, 22 Nov): the wire format, the cost, the order."""

from __future__ import annotations

import asyncio
from decimal import Decimal
from typing import Any

from licita.coach.measure import FrozenTender, extract_fields
from licita.documents.chunk import Chunk
from licita.evals.labels import Label
from licita.extract.fields import GROUPS
from licita.llm.anthropic import AnthropicClient
from licita.llm.base import AssistantMessage, LLMResponse, UserMessage
from licita.llm.metered import Metered
from licita.llm.openai_compat import OpenAICompatClient
from licita.llm.scripted import ScriptedLLM, calls
from licita.retrieval.hybrid import Hit


def test_anthropic_marks_the_cached_prefix_and_reads_cache_usage() -> None:
    client = AnthropicClient(model="m", api_key="x")
    body = client.request_body("sys", [UserMessage("campos", cached_prefix="pliego")], [], 100)
    first, second = body["messages"][0]["content"]
    assert first == {"type": "text", "text": "pliego", "cache_control": {"type": "ephemeral"}}
    assert second == {"type": "text", "text": "campos"}
    # without a prefix the message stays a plain string
    plain = client.request_body("sys", [UserMessage("hola")], [], 100)
    assert plain["messages"][0]["content"] == "hola"
    usage = {
        "input_tokens": 50,
        "output_tokens": 10,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 9000,
    }
    r = client.parse({"content": [], "stop_reason": "end_turn", "usage": usage}, 1.0)
    assert (r.input_tokens, r.cache_write_tokens, r.cache_read_tokens) == (50, 0, 9000)
    asyncio.run(client.aclose())


def test_openai_style_gets_the_prefix_as_text_and_splits_cached_tokens() -> None:
    client = OpenAICompatClient(provider="p", model="m", api_key="x", base_url="http://unused")
    body = client.request_body("sys", [UserMessage("campos", cached_prefix="pliego")], [], 100)
    assert body["messages"][1]["content"] == "pliego\n\ncampos"
    r = client.parse(
        {
            "choices": [
                {"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}
            ],
            "usage": {
                "prompt_tokens": 1000,
                "completion_tokens": 5,
                "prompt_tokens_details": {"cached_tokens": 800},
            },
        },
        1.0,
    )
    assert (r.input_tokens, r.cache_read_tokens) == (200, 800)
    asyncio.run(client.aclose())


def test_metered_prices_cache_writes_at_125_and_reads_at_10_percent() -> None:
    reply = LLMResponse(
        AssistantMessage("ok"),
        input_tokens=1_000_000,
        output_tokens=0,
        cache_write_tokens=1_000_000,
        cache_read_tokens=1_000_000,
    )
    m = Metered(ScriptedLLM([reply]), "extraction", Decimal("1"), Decimal("5"))
    asyncio.run(m.complete(system="s", messages=[UserMessage("x", cached_prefix="p")]))
    assert m.calls[0].usd == Decimal("2.35")  # 1 + 1.25 + 0.1
    assert m.calls[0].cache_read_tokens == 1_000_000
    assert m.calls[0].input.startswith("[cached prefix: 1 chars]")


class Concurrency:
    """An async fake that records how many calls were in flight when each one started."""

    provider, model = "fake", "fake"

    def __init__(self) -> None:
        self.in_flight = 0
        self.seen: list[tuple[str, int, UserMessage]] = []

    async def complete(
        self, *, system: str, messages: Any, tools: Any = (), max_tokens: int = 0
    ) -> LLMResponse:
        self.in_flight += 1
        self.seen.append((tools[0].description, self.in_flight, messages[0]))
        await asyncio.sleep(0.01)
        self.in_flight -= 1
        args = {
            n: {"value": None, "chunk_id": None, "quote": None}
            for n in tools[0].input_schema["required"]
        }
        return calls(("record_fields", args))

    async def aclose(self) -> None:
        return None


def test_with_a_shared_context_the_first_group_runs_alone_to_write_the_cache() -> None:
    chunk = Chunk("PCAP:p1:0", "PCAP", 1, "Presupuesto base: 100.000 euros.")
    hits = [Hit(chunk, 0.0, 1, 1)]
    label = Label(entry_id="https://x/1", title="t", split="dev", status="draft", fields={})
    tender = FrozenTender(label, {g.name: hits for g in GROUPS}, {chunk.id: chunk})
    llm = Concurrency()
    asyncio.run(extract_fields(llm, "Extrae.", tender, cache=True))
    assert len(llm.seen) == len(GROUPS)
    first, alone, message = llm.seen[0]
    assert GROUPS[0].name in first and alone == 1  # nothing else running: it writes the cache
    assert max(n for _, n, _ in llm.seen[1:]) > 1  # the rest run together, reading it
    assert "PCAP:p1:0" in message.cached_prefix  # the chunks are the cached part...
    assert "PCAP:p1:0" not in message.content  # ...and are not repeated after it
