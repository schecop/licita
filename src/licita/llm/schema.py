"""JSON Schemas for strict tool use.

With `strict: true` the API constrains sampling to the schema (grammar-constrained), so a tool
call can no longer come back with a bare value, a missing field or an invented one (20913966
sent "budget_eur": "88838.89", 22 Nov). Strict mode needs every object closed
(`additionalProperties: false`) and caps a request at 16 parameters with union types
(`["string", "null"]`) and 24 optional ones (Claude docs, structured outputs, checked 23 Nov):
`union_count` lets a test hold every tool under the cap.
"""

from __future__ import annotations

from typing import Any

MAX_UNIONS = 16


def closed(schema: dict[str, Any]) -> dict[str, Any]:
    """A copy with `additionalProperties: false` on every object that lists its properties."""
    out = dict(schema)
    if "properties" in out:
        out["properties"] = {k: closed(v) for k, v in out["properties"].items()}
        out["additionalProperties"] = False
    if isinstance(out.get("items"), dict):
        out["items"] = closed(out["items"])
    return out


def union_count(schema: dict[str, Any]) -> int:
    """Parameters whose type is a union (a type list or anyOf), the way strict mode counts them."""
    n = int(isinstance(schema.get("type"), list) or "anyOf" in schema)
    n += sum(union_count(v) for v in schema.get("properties", {}).values())
    if isinstance(schema.get("items"), dict):
        n += union_count(schema["items"])
    return n
