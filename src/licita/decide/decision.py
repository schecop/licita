"""The go / no-go: by code when it can, by the model for what code leaves open, then the cascade.

Who decides, in order:
1. Feed rules (licita.rules) fail -> no-go by code, citing the feed field.
2. No documents -> no decision: review.
3. A solvency requirement plainly failed (licita.decide.requirements) -> no-go by code, citing the
   clause.
4. Otherwise the decision model: go / no-go + confidence + the deciding clause, or `needs_info`
   when the call hinges on something about the company that Licita does not know yet (ADR-0004):
   the model names the fact keys it needs instead of guessing, and the tender goes to review
   while the company is asked.

The cascade then routes the model's decision: auto-accepted only with a verified citation and a
confidence at or above the threshold; everything else goes to the review inbox. The threshold is a
placeholder until the evals measure the value that gives >= 95% precision (CLAUDE.md).

The model sees what Licita knows about the company (the current facts, with their status) and
the catalogue of fact keys, known or not, so it can only ask for keys that exist. Opening the
questions and recording the facts a decision used is the caller's job: the graph stays free of
the database.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from licita.decide.requirements import Requirement
from licita.documents.chunk import Chunk
from licita.extract.citations import Citation, FieldResult, check_field
from licita.knowledge import Fact, FactKey
from licita.llm.base import LLMClient, ToolSpec, UserMessage
from licita.llm.schema import closed
from licita.profile import CompanyProfile

TOOL = "decide"


def decision_schema(keys: Sequence[str]) -> dict[str, Any]:
    """The tool schema. `needs_info` is offered only when there is a catalogue to ask from, and
    its keys are an enum of that catalogue: the model cannot invent a key."""
    decisions = ["go", "no_go", "needs_info"] if keys else ["go", "no_go"]
    properties: dict[str, Any] = {
        "decision": {"type": "string", "enum": decisions},
        # 0-1, said in the prompt and clamped by code: strict tool use rejects minimum/maximum
        "confidence": {"type": "number"},
        "reason": {"type": "string"},
        "chunk_id": {"type": ["string", "null"]},
        "quote": {"type": ["string", "null"]},
    }
    if keys:
        properties["needs_info"] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "enum": list(keys)},
                    "why": {"type": "string"},
                },
                "required": ["key", "why"],
            },
        }
    return closed(
        {
            "type": "object",
            "properties": properties,
            "required": ["decision", "confidence", "reason", "chunk_id", "quote"],
        }
    )


DecidedBy = Literal["rules", "requirements", "model", "none"]


@dataclass(frozen=True)
class NeedInfo:
    key: str
    why: str  # what the decision needs, for the reviewer; the company gets the generic question


@dataclass(frozen=True)
class Outcome:
    decision: Literal["go", "no_go"] | None
    route: Literal["auto", "review"]
    decided_by: DecidedBy
    reason: str
    confidence: float | None = None
    citation: Citation | None = None
    needs_info: tuple[NeedInfo, ...] = ()  # set: no decision until the company answers
    facts_used: tuple[int, ...] = ()  # the company facts the model was shown


def cascade(
    decision: Literal["go", "no_go"],
    confidence: float,
    reason: str,
    citation: Citation | None,
    threshold: float,
    facts_used: tuple[int, ...] = (),
) -> Outcome:
    if citation is None:
        return Outcome(
            decision,
            "review",
            "model",
            f"{reason} [uncited: to review]",
            confidence,
            facts_used=facts_used,
        )
    route: Literal["auto", "review"] = "auto" if confidence >= threshold else "review"
    return Outcome(decision, route, "model", reason, confidence, citation, facts_used=facts_used)


def render_company(
    profile: CompanyProfile, facts: Sequence[Fact], catalogue: Sequence[FactKey]
) -> str:
    """The company as the decision model reads it: the profile basics, what has been learned
    (with status), and the keys nobody has answered yet."""
    basics = profile.model_dump(mode="json", include={"name", "summary", "solvency"})
    known = {f.key: f for f in facts}
    learned = [
        {"clave": f.key, "estado": f.status, "valor": f.value, "fuente": f.source} for f in facts
    ]
    keys = [
        {
            "clave": k.key,
            "tema": k.description,
            "conocido": "sí"
            if (f := known.get(k.key)) and f.status == "complete"
            else "en parte"
            if f
            else "no",
        }
        for k in catalogue
    ]
    return (
        f"Perfil:\n{json.dumps(basics, ensure_ascii=False, indent=1)}\n\n"
        f"Lo que sabemos de la empresa:\n{json.dumps(learned, ensure_ascii=False, indent=1)}\n\n"
        f"Temas sobre los que se puede preguntar a la empresa:\n"
        f"{json.dumps(keys, ensure_ascii=False, indent=1)}"
    )


def render_request(
    profile: CompanyProfile,
    title: str,
    fields: Mapping[str, FieldResult],
    requirements: Sequence[Requirement],
    chunks: Sequence[Chunk],
    facts: Sequence[Fact] = (),
    catalogue: Sequence[FactKey] = (),
) -> str:
    data = {
        name: {
            "value": f.value,
            "check": f.check,
            "chunk_id": f.citation.chunk_id if f.citation else None,
        }
        for name, f in fields.items()
    }
    checks = [{"name": r.name, "verdict": r.verdict, "reason": r.reason} for r in requirements]
    cited = "\n\n".join(c.render() for c in chunks)
    return (
        f"Licitación: {title}\n\n"
        f"Empresa:\n{render_company(profile, facts, catalogue)}\n\n"
        f"Datos extraídos:\n{json.dumps(data, ensure_ascii=False, indent=1)}\n\n"
        f"Comprobaciones del código:\n{json.dumps(checks, ensure_ascii=False, indent=1)}\n\n"
        f"Fragmentos citados:\n\n{cited}\n\nLlama a {TOOL}."
    )


def _needs(args: Mapping[str, Any], keys: Sequence[str]) -> tuple[NeedInfo, ...]:
    """The keys asked for, known to the catalogue, once each (a provider may skip the enum)."""
    seen: dict[str, NeedInfo] = {}
    for item in args.get("needs_info") or []:
        if isinstance(item, Mapping) and item.get("key") in keys and item["key"] not in seen:
            seen[item["key"]] = NeedInfo(item["key"], str(item.get("why", "")))
    return tuple(seen.values())


def _json_object(text: str) -> dict[str, Any]:
    """The first {...} in a reply that parses as a JSON object; {} otherwise."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return {}
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


async def model_decision(
    llm: LLMClient,
    system: str,
    request: str,
    chunks: Mapping[str, Chunk],
    threshold: float,
    max_tokens: int = 2048,
    keys: Sequence[str] = (),
    facts_used: tuple[int, ...] = (),
    mode: Literal["tool", "json"] = "tool",
) -> Outcome:
    """`mode="json"`: the same schema asked as JSON in the text, for models whose tool calls
    need another API (GPT-6.1 Terra on Chat Completions); the reply is checked the same way."""
    schema = decision_schema(keys)
    if mode == "json":
        request = (
            f"{request}\n\nResponde solo con un objeto JSON que cumpla este esquema, sin texto "
            f"alrededor:\n{json.dumps(schema, ensure_ascii=False)}"
        )
    response = await llm.complete(
        system=system,
        messages=[UserMessage(request)],
        tools=[ToolSpec(TOOL, "Registra la decisión con su cita.", schema, strict=True)]
        if mode == "tool"
        else [],
        max_tokens=max_tokens,
    )
    if response.stop == "max_tokens":  # a cut tool call may still hold "go" and nothing else
        return Outcome(None, "review", "model", "the decision was cut at max_tokens")
    if mode == "json":
        args = _json_object(response.text)
    else:
        call = next((c for c in response.tool_calls if c.name == TOOL), None)
        args = call.arguments if call and not call.bad_arguments else {}
    decision = args.get("decision")
    reason = str(args.get("reason", ""))
    confidence = min(max(float(args.get("confidence") or 0), 0.0), 1.0)
    if decision == "needs_info":
        needs = _needs(args, keys)
        if not needs:
            return Outcome(
                None,
                "review",
                "model",
                f"needs_info without a known key: {reason}",
                facts_used=facts_used,
            )
        checked = check_field("decision", {"value": decision, **args}, chunks)
        return Outcome(
            None, "review", "model", reason, confidence, checked.citation, needs, facts_used
        )
    if decision not in ("go", "no_go"):
        return Outcome(None, "review", "model", "the decision model returned no decision")
    checked = check_field("decision", {"value": decision, **args}, chunks)
    return cascade(decision, confidence, reason, checked.citation, threshold, facts_used)
