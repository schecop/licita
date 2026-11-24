"""Strict tool use: every tool schema Licita sends must compile, or the API answers 400.

Limits from the Claude docs (structured outputs, checked 23 Nov): every object closed, at most 16
parameters with union types per request, no numeric or string-length constraints, no oneOf.
"""

from __future__ import annotations

from typing import Any

import pytest

from licita.decide.decision import decision_schema
from licita.extract.fields import GROUPS, tool_schema
from licita.llm.anthropic import AnthropicClient
from licita.llm.base import ToolSpec, UserMessage
from licita.llm.openai_compat import OpenAICompatClient
from licita.llm.schema import MAX_UNIONS, closed, union_count

UNSUPPORTED = {"minimum", "maximum", "multipleOf", "minLength", "maxLength", "oneOf", "not"}

SCHEMAS = {
    **{f"extraction:{g.name}": tool_schema(g) for g in GROUPS},
    **{f"extraction+status:{g.name}": tool_schema(g, status=True) for g in GROUPS},
    "decision": decision_schema([]),
    "decision+needs_info": decision_schema(["max_people_per_contract", "ens_level"]),
}


def _objects(s: dict[str, Any]) -> list[dict[str, Any]]:
    out = [s] if "properties" in s else []
    for v in s.get("properties", {}).values():
        out += _objects(v)
    if isinstance(s.get("items"), dict):
        out += _objects(s["items"])
    return out


def _subschemas(s: Any) -> list[dict[str, Any]]:
    if isinstance(s, dict):
        return [s, *(x for v in s.values() for x in _subschemas(v))]
    if isinstance(s, list):
        return [x for v in s for x in _subschemas(v)]
    return []


def _keywords(s: Any) -> set[str]:
    if isinstance(s, dict):
        return set(s) | {k for v in s.values() for k in _keywords(v)}
    if isinstance(s, list):
        return {k for v in s for k in _keywords(v)}
    return set()


@pytest.mark.parametrize("name", list(SCHEMAS))
def test_every_tool_schema_fits_strict_mode(name: str) -> None:
    schema = SCHEMAS[name]
    assert all(o.get("additionalProperties") is False for o in _objects(schema))
    # the solvency group was at 19 with nullable chunk_id and quote (23 Nov)
    assert union_count(schema) <= MAX_UNIONS
    assert not _keywords(schema) & UNSUPPORTED
    # an enum under a type list is rejected with a 400 (23 Nov): enums take one type
    for s in _subschemas(schema):
        assert not ("enum" in s and isinstance(s.get("type"), list)), s


def test_closed_and_union_count() -> None:
    s = {
        "type": "object",
        "properties": {
            "a": {"type": ["string", "null"]},
            "b": {"type": "array", "items": {"type": "object", "properties": {"c": {}}}},
        },
    }
    c = closed(s)
    assert c["additionalProperties"] is False
    assert c["properties"]["b"]["items"]["additionalProperties"] is False
    assert "additionalProperties" not in s  # a copy, the original untouched
    assert union_count(c) == 1


def test_adapters_send_strict_only_when_asked() -> None:
    schema = closed({"type": "object", "properties": {}})
    tools = [ToolSpec("strict_one", "d", schema, strict=True), ToolSpec("loose", "d", schema)]
    msgs = [UserMessage("x")]
    a = AnthropicClient(model="m", api_key="x").request_body("s", msgs, tools, 10)["tools"]
    assert a[0]["strict"] is True and "strict" not in a[1]
    o = OpenAICompatClient(provider="p", model="m", api_key="x", base_url="http://x").request_body(
        "s", msgs, tools, 10
    )["tools"]
    assert o[0]["function"]["strict"] is True and "strict" not in o[1]["function"]


def test_status_comes_before_the_citation_and_the_value() -> None:
    """Strict mode emits properties in schema order when all are required (Claude docs)."""
    field = tool_schema(GROUPS[0], status=True)["properties"]["budget_eur"]
    assert list(field["properties"]) == ["status", "chunk_id", "quote", "value"]
    assert field["required"] == ["status", "chunk_id", "quote", "value"]
