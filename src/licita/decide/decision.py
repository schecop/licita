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

The cascade then routes the model's decision: "auto" only with a verified citation and a
confidence at or above the threshold. Since 24 Nov nobody reviews by hand: the company sees
three outcomes (`client_status`): discarded (a cited no-go, "auto"), candidate (any go, and any
no-go short of the threshold), needs_info. So the threshold is the confidence a no-go needs to
discard, chosen by the evals as the lowest that discards no labelled go (`licita eval`).

The model sees what Licita knows about the company (the current facts, with their status) and
the catalogue of fact keys, known or not, so it can only ask for keys that exist. Opening the
questions and recording the facts a decision used is the caller's job: the graph stays free of
the database.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

from licita.decide.requirements import Requirement
from licita.documents.chunk import Chunk
from licita.extract.citations import Citation, FieldResult, check_field
from licita.knowledge import Fact, FactKey
from licita.llm.base import LLMClient, ToolSpec, UserMessage
from licita.llm.schema import closed
from licita.profile import CompanyProfile

TOOL = "decide"


BASE_REQUIRED = ("decision", "confidence", "reason", "chunk_id", "quote")
WEIGH_FIELDS: dict[str, Any] = {
    "a_favor": {
        "type": "array",
        "description": "razones para presentarse, antes de decidir",
        "items": {"type": "string"},
    },
    "en_contra": {
        "type": "array",
        "description": "razones para no presentarse, antes de decidir",
        "items": {
            "type": "object",
            "properties": {
                "razon": {"type": "string"},
                "tipo": {"type": "string", "enum": ["requisito_excluyente", "juicio"]},
            },
            "required": ["razon", "tipo"],
        },
    },
}


def _evidence_fields(keys: Sequence[str]) -> dict[str, Any]:
    """`en_contra` with its proof (E19): the pliego clause and the company fact it contradicts."""
    con = WEIGH_FIELDS["en_contra"]["items"]
    return {
        **WEIGH_FIELDS,
        "en_contra": {
            **WEIGH_FIELDS["en_contra"],
            "items": {
                "type": "object",
                "properties": {
                    **con["properties"],
                    "chunk_id": {"type": "string"},  # "" = no clause
                    "quote": {"type": "string"},
                    "dato_empresa": {"type": "string", "enum": [*keys, ""]},
                },
                "required": [*con["required"], "chunk_id", "quote", "dato_empresa"],
            },
        },
    }


def decision_schema(
    keys: Sequence[str], weigh: bool = False, evidence: bool = False
) -> dict[str, Any]:
    """The tool schema. `needs_info` is offered only when there is a catalogue to ask from, and
    its keys are an enum of that catalogue: the model cannot invent a key.

    `weigh` (E18, Pablo's idea, 24 Nov): the reasons for and against come first. The model
    writes the call left to right in schema order (strict mode), so with `decision` first the
    reasons and the confidence are written after the verdict and defend it ("por lo que la
    confianza es moderada", Calp); with the reasons first, the verdict is written over both
    sides, and each reason against says whether it is a requirement the company fails or a
    judgement.

    `evidence` (E19, implies weigh): each reason against also carries the clause (chunk_id and
    quote) and the company fact key it contradicts, so code can check both (`Con.proven`)."""
    decisions = ["go", "no_go", "needs_info"] if keys else ["go", "no_go"]
    weigh = weigh or evidence
    properties: dict[str, Any] = (
        _evidence_fields(keys) if evidence else dict(WEIGH_FIELDS) if weigh else {}
    )
    properties |= {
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
            "required": [*(WEIGH_FIELDS if weigh else ()), *BASE_REQUIRED],
        }
    )


DecidedBy = Literal["rules", "requirements", "model", "none"]


@dataclass(frozen=True)
class NeedInfo:
    key: str
    why: str  # what the decision needs, for the reviewer; the company gets the generic question


Status = Literal["candidate", "discarded", "needs_info"]


def client_status(
    decision: str | None,
    decided_by: str,
    confidence: float | None,
    cited: bool,
    needs_info: bool,
    threshold: float,
    proven: bool = False,
) -> Status:
    """What the company sees (24 Nov, Pablo: nobody reviews by hand). Only a cited no-go is
    discarded: by code (rules, requirements), or by the model at or above the threshold, or
    (E19) with a proven excluding requirement: a clause whose quote checked and a company fact
    that exists, both named by the model (`Con.proven`). Every other outcome is a candidate, a
    go and a doubtful no-go alike, because a wrong candidate costs the company minutes of
    reading and a wrong discard loses the tender it was looking for. A missing company fact is
    a question to the company, not a decision."""
    if needs_info:
        return "needs_info"
    if decision == "no_go":
        if decided_by in ("rules", "requirements"):
            return "discarded"
        if decided_by == "model" and proven:
            return "discarded"
        if decided_by == "model" and cited and confidence is not None and confidence >= threshold:
            return "discarded"
    return "candidate"


@dataclass(frozen=True)
class Con:
    """A reason against. `requisito_excluyente` with proof (E19): the clause it cites checked
    in the pliego, and the company fact it names exists and is complete."""

    reason: str
    kind: str  # requisito_excluyente | juicio
    citation: Citation | None = None  # set only when the quote checked
    fact_key: str | None = None
    fact_known: bool = False

    @property
    def proven(self) -> bool:
        return self.kind == "requisito_excluyente" and self.citation is not None and self.fact_known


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
    # with the `weigh` schema: the reasons for, and against (reason, requirement or judgement)
    pros: tuple[str, ...] = ()
    cons: tuple[Con, ...] = ()

    @property
    def proven(self) -> bool:
        """A no-go resting on at least one proven excluding requirement (E19)."""
        return self.decision == "no_go" and any(c.proven for c in self.cons)

    @property
    def status(self) -> Status:
        """`client_status` at the threshold the cascade applied: for the model, route "auto"
        means cited and confident enough; code decisions are always "auto"."""
        if self.needs_info:
            return "needs_info"
        if self.decision == "no_go" and (self.route == "auto" or self.proven):
            return "discarded"
        return "candidate"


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


def unestablished_note(missing: Sequence[str]) -> str:
    """Appended to the request when solvency was not found in the pliegos (graph, `decide`)."""
    return (
        "\n\nAviso: la solvencia no se pudo establecer a partir de los pliegos ("
        + ", ".join(missing)
        + "). Puede que el procedimiento no la exija (abierto simplificado abreviado) o "
        "que no se haya encontrado; no supongas que la empresa la cumple ni que la "
        "incumple."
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
    weigh: bool = False,
    evidence: bool = False,
    known: Collection[str] = (),
) -> Outcome:
    """`mode="json"`: the same schema asked as JSON in the text, for models whose tool calls
    need another API (GPT-6.1 Terra on Chat Completions); the reply is checked the same way.
    `weigh`: reasons for and against before the verdict (`decision_schema`). `evidence`: each
    reason against with its clause and company fact; `known`: the fact keys the company has
    answered completely, the only ones a proof may name."""
    schema = decision_schema(keys, weigh, evidence)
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
    outcome = _outcome(args, chunks, threshold, keys, facts_used)
    pros = tuple(str(x) for x in args.get("a_favor") or [])
    cons = tuple(_con(x, chunks, known) for x in args.get("en_contra") or [] if isinstance(x, dict))
    return replace(outcome, pros=pros, cons=cons) if pros or cons else outcome


def _con(x: Mapping[str, Any], chunks: Mapping[str, Chunk], known: Collection[str]) -> Con:
    """A reason against, its clause checked like any citation and its fact looked up."""
    reason, kind = str(x.get("razon", "")), str(x.get("tipo", ""))
    citation = None
    if x.get("quote"):
        raw = {"value": reason, "chunk_id": x.get("chunk_id"), "quote": x.get("quote")}
        citation = check_field("en_contra", raw, chunks).citation
    key = str(x.get("dato_empresa") or "") or None
    return Con(reason, kind, citation, key, key is not None and key in known)


def _outcome(
    args: Mapping[str, Any],
    chunks: Mapping[str, Chunk],
    threshold: float,
    keys: Sequence[str],
    facts_used: tuple[int, ...],
) -> Outcome:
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
