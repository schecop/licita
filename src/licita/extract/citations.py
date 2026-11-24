"""Every quote a model returns is checked by code against the chunk it names.

A citation is only as good as this check: a model can return a plausible clause that is not in
the pliego, or the right clause under the wrong chunk id. Matching is on folded text (case,
accents and layout whitespace ignored), and a quote with an ellipsis ("... hasta ...") matches if
its pieces appear in the chunk in order.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from licita.documents.chunk import Chunk
from licita.retrieval.text import fold

Check = Literal[
    "verified",
    "explicit_none",
    "not_found",
    "uncited",
    "unknown_chunk",
    "bad_quote",
    "truncated",  # the model's answer was cut at max_tokens: nothing it said is used
    "refused",  # the model declined the extraction call
    "no_answer",  # text instead of the tool call, or arguments that do not parse
]


@dataclass(frozen=True)
class Citation:
    chunk_id: str
    doc: str
    page: int
    quote: str


@dataclass(frozen=True)
class FieldResult:
    name: str
    value: Any
    check: Check
    citation: Citation | None  # set only when the quote was verified

    @property
    def usable(self) -> bool:
        """A value code may act on: found and cited, or explicitly absent and cited."""
        return self.check in ("verified", "explicit_none")


def quote_in(quote: str, text: str) -> bool:
    pieces = [p for p in (fold(x) for x in re.split(r"\.\.\.|…", quote)) if p]
    haystack, at = fold(text), 0
    for piece in pieces:
        found = haystack.find(piece, at)
        if found < 0:
            return False
        at = found + len(piece)
    return bool(pieces)


def _abbreviated(chunk_id: str, quote: str, chunks: Mapping[str, Chunk]) -> Chunk | None:
    """A chunk id the model shortened ("b8" for "PPT:b8": block ids invite it, 23 Nov): the one
    chunk whose id ends with it and whose text holds the quote; None if none or several."""
    matches = [
        c for cid, c in chunks.items() if cid.endswith(":" + chunk_id) and quote_in(quote, c.text)
    ]
    return matches[0] if len(matches) == 1 else None


def _empty(value: Any) -> bool:
    return value is None or value == []


def check_field(name: str, raw: Any, chunks: Mapping[str, Chunk]) -> FieldResult:
    raw = raw or {}
    # a model sometimes sends the bare value ("budget_eur": "88838.89") instead of
    # {value, chunk_id, quote}: a value with no citation, so uncited, never a crash (FAILURES.md)
    if not isinstance(raw, Mapping):
        raw = {"value": raw}
    value, chunk_id, quote = raw.get("value"), raw.get("chunk_id"), raw.get("quote")
    # an explicit status (tool_schema(status=True)) overrides what the nulls would say: a value
    # sent with "not_found" is not used, "not_required" needs its quote like any waiver, and
    # "found" with nothing in it is not found
    status = raw.get("status")
    if status == "not_found" or (status == "found" and _empty(value)):
        return FieldResult(name, None, "not_found", None)
    if status == "not_required":
        if not chunk_id or not quote:
            return FieldResult(name, None, "not_found", None)
        value = None
    # the request shows ids as "[PCAP:p6:1]"; models sometimes copy the brackets
    if isinstance(chunk_id, str):
        chunk_id = chunk_id.strip().strip("[]").strip()
    if not chunk_id or not quote:
        return FieldResult(name, value, "not_found" if _empty(value) else "uncited", None)
    chunk = chunks.get(chunk_id) or _abbreviated(chunk_id, quote, chunks)
    if chunk is None:
        return FieldResult(name, value, "unknown_chunk", None)
    if not quote_in(quote, chunk.text):
        return FieldResult(name, value, "bad_quote", None)
    citation = Citation(chunk.id, chunk.doc, chunk.page_of(quote), quote)
    return FieldResult(name, value, "explicit_none" if _empty(value) else "verified", citation)
