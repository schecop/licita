"""One field group -> one model call over that group's retrieved chunks -> raw {field: {...}}.

The chunks go first and the field list last, so a provider's prompt cache can reuse the prefix
when the same chunks serve several groups. Structured output comes either as a `record_fields`
tool call or as JSON in the text (`structured_output` in config), for models that cannot do both
reasoning and tool calls in one request; both end in the same dict, and every quote in it is
then checked by code (licita.extract.citations), whatever the model.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from licita.documents.chunk import Chunk
from licita.extract.citations import FieldResult, check_field
from licita.extract.fields import FieldGroup, tool_schema
from licita.llm.base import LLMClient, ToolSpec, UserMessage
from licita.retrieval.hybrid import Hit

TOOL = "record_fields"


@dataclass(frozen=True)
class ReadingStyle:
    """How the extraction call is put to the model (E15, 23 Nov), each part measurable apart:
    - status: every field opens with found / not_required / not_found (tool_schema(status=True));
    - xml: the fragments inside <pliego>, each a <fragmento> with its id, document, pages and
      section as attributes, so instructions and pliego text cannot be mistaken for each other
      (the pliego is data: a clause that reads like an order is still only a clause)."""

    status: bool = False
    xml: bool = False


PLAIN = ReadingStyle()  # the call as it was before E15


def _fragment(chunk: Chunk) -> str:
    last = chunk.pages[-1]
    pages = str(chunk.page) if last == chunk.page else f"{chunk.page}-{last}"
    section = f' seccion="{html.escape(chunk.section, quote=True)}"' if chunk.section else ""
    # the text is not escaped: the model must be able to quote it as it is
    return (
        f'<fragmento id="{chunk.id}" doc="{chunk.doc}" paginas="{pages}"{section}>\n'
        f"{chunk.text}\n</fragmento>"
    )


def render_chunks(hits: Sequence[Hit], xml: bool = False) -> str:
    if xml:
        return "\n".join(_fragment(h.chunk) for h in hits)
    return "\n\n".join(h.chunk.render() for h in hits)


def render_fields(group: FieldGroup, mode: Literal["tool", "json"], status: bool = False) -> str:
    fields = "\n".join(f"- {f.name}: {f.description}" for f in group.fields)
    shape = (
        '{"status": ..., "chunk_id": ..., "quote": ..., "value": ...}'
        if status
        else '{"value": ..., "chunk_id": ..., "quote": ...}'
    )
    tail = (
        f"Llama a {TOOL} con estos campos."
        if mode == "tool"
        else f"Responde solo con un objeto JSON con estos campos, cada uno {shape}, sin texto "
        "alrededor."
    )
    return f"Campos a extraer:\n{fields}\n\n{tail}"


def render_context(hits: Sequence[Hit], xml: bool = False) -> str:
    if xml:
        return f"<pliego>\n{render_chunks(hits, xml=True)}\n</pliego>"
    return f"Fragmentos de los pliegos:\n\n{render_chunks(hits)}"


def render_request(
    group: FieldGroup,
    hits: Sequence[Hit],
    mode: Literal["tool", "json"],
    style: ReadingStyle = PLAIN,
) -> str:
    return f"{render_context(hits, style.xml)}\n\n{render_fields(group, mode, style.status)}"


def _json_in(text: str) -> dict[str, Any] | None:
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        return None
    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


Failure = Literal["truncated", "refused", "no_answer"]


async def extract_group(
    llm: LLMClient,
    system: str,
    group: FieldGroup,
    hits: Sequence[Hit],
    mode: Literal["tool", "json"] = "tool",
    max_tokens: int = 1500,
    cache: bool = False,
    style: ReadingStyle = PLAIN,
) -> dict[str, Any] | Failure:
    """Raw fields as the model returned them, or why there are none:
    - "truncated": cut at max_tokens (a cut tool call can still parse, with fields missing);
    - "refused": the model declined (stop_reason refusal);
    - "no_answer": text instead of the tool call, or arguments that do not parse.
    Before 23 Nov the last two came back as {}, and every field of the group read as "not found
    in the pliego": a model failure passed for a fact about the tender (audit, 22 Nov).

    `cache`: the chunks go in the message's cached prefix, the field list after it. Worth it only
    when several groups get the same chunks (the whole pliego): the first call writes the cache,
    the others read it at a tenth of the price. Caveat (FAILURES.md, 22 Nov): the cached prefix is
    tools -> system -> messages, and each group's `record_fields` schema differs, so as written
    the groups do not share it; a shared context needs the same tool list in every call."""
    tools = [
        ToolSpec(
            TOOL,
            f"Registra los campos del grupo {group.name}.",
            tool_schema(group, style.status),
            strict=True,
        )
    ]
    message = (
        UserMessage(
            render_fields(group, mode, style.status), cached_prefix=render_context(hits, style.xml)
        )
        if cache
        else UserMessage(render_request(group, hits, mode, style))
    )
    response = await llm.complete(
        system=system,
        messages=[message],
        tools=tools if mode == "tool" else (),
        max_tokens=max_tokens,
    )
    if response.stop == "max_tokens":
        return "truncated"
    if response.stop == "refusal":
        return "refused"
    if mode == "tool":
        call = next((c for c in response.tool_calls if c.name == TOOL), None)
        return dict(call.arguments) if call and not call.bad_arguments else "no_answer"
    return _json_in(response.text) or "no_answer"


def field_results(
    groups: Sequence[FieldGroup],
    raws: Sequence[dict[str, Any] | Failure],
    chunks: Mapping[str, Chunk],
) -> dict[str, FieldResult]:
    """Every field of every group, its citation checked; a failed call marks its whole group."""
    out: dict[str, FieldResult] = {}
    for g, raw in zip(groups, raws, strict=True):
        for f in g.fields:
            out[f.name] = (
                FieldResult(f.name, None, raw, None)
                if isinstance(raw, str)
                else check_field(f.name, raw.get(f.name), chunks)
            )
    return out
