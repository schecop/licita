"""What the extraction reads out of the pliegos: field groups, each with its own retrieval query.

One model call per group, over the chunks retrieved for that group's query. Grouping keeps each
prompt short and on one topic (the retrieval for "solvencia" and for "criterios de adjudicación"
finds different clauses), and one call per group, not per field, keeps the cost per tender at
~5 calls. The queries are in the pliegos' own wording, because BM25 matches words.

Every field comes back as {value, chunk_id, quote}:
- value set, with a citation: found and cited;
- value null, with a citation: the pliego says explicitly there is none ("No se exige
  clasificación");
- value null, no citation: not found in the retrieved chunks.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

NUMBER_OR_NULL: dict[str, Any] = {"type": ["number", "null"]}


def _solvency_schema(kinds: list[str]) -> dict[str, Any]:
    """Solvency as the pliego states it (ADR-0003): criteria, each a kind with a fixed amount, an
    amount relative to the contract (multiple x base) or none; any_of for "o bien"."""
    return {
        "type": ["object", "null"],
        "properties": {
            "any_of": {"type": "boolean"},
            "criteria": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": kinds},
                        "amount_eur": NUMBER_OR_NULL,
                        "multiple": NUMBER_OR_NULL,
                        "base": {
                            "type": ["string", "null"],
                            "enum": ["annual_value", "estimated_value", "budget", None],
                        },
                    },
                    "required": ["kind", "amount_eur", "multiple", "base"],
                },
            },
        },
        "required": ["any_of", "criteria"],
    }


@dataclass(frozen=True)
class Field:
    name: str
    value_schema: dict[str, Any]
    description: str  # what to extract, as the model reads it


@dataclass(frozen=True)
class FieldGroup:
    name: str
    query: str
    fields: tuple[Field, ...]
    # extra (query, k) searches for fields one group query misses; their chunks are added to the
    # group's (FIELD_QUERIES below, measured with scripts/retrieval_eval.py)
    extra: tuple[tuple[str, int], ...] = ()
    # what each search looks for, as the reranker reads it: one instruction per search, the
    # group query's first, then one per `extra`. BM25 and embeddings score query and passage
    # apart; the reranker reads them together, so it can tell a required certification from
    # one that only scores points
    rerank: tuple[str, ...] = ()
    # small-to-big for this group: search chunks, read their parent blocks (config
    # analysis.parent_*). On only for solvency (23 Nov, ADR-0006): its clauses put the condition,
    # the amount and the "o bien" apart, and blocks raised technical solvency 56% -> 72% dev,
    # 60% -> 70% heldout; for place and duration they added look-alike text and lost points
    read_blocks: bool = False

    def searches(self) -> list[tuple[str, int, str]]:
        """(query, k without a reranker, rerank instruction) for each search, in order."""
        queries = [(self.query, 0), *self.extra]
        instructions = self.rerank or tuple(q for q, _ in queries)
        if len(instructions) != len(queries):
            raise ValueError(
                f"group {self.name}: {len(queries)} searches, "
                f"{len(instructions)} rerank instructions"
            )
        return [(q, k, i) for (q, k), i in zip(queries, instructions, strict=True)]


GROUPS: tuple[FieldGroup, ...] = (
    FieldGroup(
        "economics",
        "presupuesto base de licitación valor estimado del contrato importe IVA excluido "
        "plazo de ejecución duración meses prórroga",
        (
            Field(
                "budget_eur", NUMBER_OR_NULL, "Presupuesto base de licitación sin IVA, en euros."
            ),
            Field(
                "estimated_value_eur",
                NUMBER_OR_NULL,
                "Valor estimado del contrato sin IVA (incluye prórrogas y modificaciones), "
                "en euros.",
            ),
            Field(
                "duration_months",
                NUMBER_OR_NULL,
                "Plazo de ejecución inicial en meses, sin contar prórrogas.",
            ),
            Field(
                "max_duration_months",
                NUMBER_OR_NULL,
                "Duración máxima en meses incluidas todas las prórrogas posibles (24 meses con "
                "una prórroga de 12 son 36). Igual a la inicial si no hay prórrogas.",
            ),
        ),
        (
            (
                "duración del contrato plazo de ejecución años meses prórroga prórrogas "
                "duración máxima",
                4,
            ),
        ),
        rerank=(
            "Cláusula que fija el presupuesto base de licitación y el valor estimado del "
            "contrato, con sus importes en euros.",
            "Cláusula que fija la duración o plazo de ejecución del contrato y sus posibles "
            "prórrogas.",
        ),
    ),
    FieldGroup(
        "deadline",
        "plazo de presentación de ofertas proposiciones fecha hora límite",
        (
            Field(
                "submission_deadline",
                {"type": ["string", "null"]},
                "Fecha y hora límite de presentación de ofertas, 'YYYY-MM-DD HH:MM' (hora de "
                "Madrid; 23:59 si no se indica hora).",
            ),
        ),
        rerank=("Fecha y hora límite de presentación de ofertas.",),
    ),
    FieldGroup(
        "solvency",
        "solvencia económica financiera volumen anual de negocios seguro responsabilidad "
        "patrimonio neto solvencia técnica profesional servicios similares importe certificación "
        "ISO esquema nacional de seguridad clasificación",
        (
            Field(
                "economic_solvency",
                _solvency_schema(["turnover", "insurance", "net_worth", "other"]),
                "Solvencia económica y financiera tal como la exige el pliego: un criterio por "
                "medio (volumen anual de negocios = turnover, seguro de responsabilidad "
                "civil/indemnización = insurance, patrimonio neto = net_worth, otro = other). "
                "amount_eur si el pliego da la cifra en euros (aunque también dé la fórmula); si "
                "solo da una fórmula, multiple y base ('1,5 veces el valor anual medio' = 1.5 y "
                "annual_value; 'igual o superior al valor estimado' = 1 y estimated_value; sobre "
                "el presupuesto de licitación = budget). any_of true si basta con uno de los "
                "criterios ('o bien'). null con cita si el pliego dice que no se exige.",
            ),
            Field(
                "technical_solvency",
                _solvency_schema(["similar_services", "works_list", "staff", "other"]),
                "Solvencia técnica o profesional tal como la exige el pliego: un criterio por "
                "medio (importe de servicios similares = similar_services, relación de trabajos "
                "sin importe mínimo = works_list, titulación o medios personales = staff, otro = "
                "other), con amount_eur o multiple y base como en la solvencia económica. "
                "any_of true si basta con uno. null con cita si el pliego dice que no se exige.",
            ),
            Field(
                "certifications",
                {"type": ["array", "null"], "items": {"type": "string"}},
                "Certificaciones que el licitador debe poseer y acreditar para poder participar "
                "(solvencia técnica o requisito de admisión): ISO, ENS con su categoría... No "
                "incluyas normas o buenas prácticas que el adjudicatario deba seguir al ejecutar "
                "el contrato ('adoptará estándares tales como...'), ni certificaciones que solo "
                "puntúan como criterio de adjudicación. Lista vacía con cita si el pliego dice "
                "que no se exigen.",
            ),
            Field(
                "classification",
                {"type": ["string", "null"]},
                "Clasificación empresarial exigida (grupo, subgrupo, categoría). null con cita si "
                "el pliego dice que no se exige.",
            ),
        ),
        # two searches worded like the clauses they look for: technical solvency 62% -> 88% of
        # labelled quotes retrieved on dev, 80% -> 100% on heldout; certifications 25% -> 50% on
        # heldout; all fields 83% -> 86% dev, 82% -> 87% heldout (scripts/retrieval_eval.py,
        # 22 Nov). The gain is the extra searches, not the embedder: OpenAI embeddings with the
        # same searches scored 90% dev but 81% heldout
        (
            (
                "Para acreditar la solvencia técnica el licitador deberá haber ejecutado servicios "
                "de igual o similar naturaleza por un importe anual acumulado igual o superior a "
                "euros.",
                4,
            ),
            (
                "El licitador deberá estar en posesión de la certificación ISO 27001 o de la "
                "conformidad con el Esquema Nacional de Seguridad de categoría media.",
                4,
            ),
        ),
        rerank=(
            "Requisitos de solvencia económica y financiera y de solvencia técnica o profesional "
            "que el licitador debe acreditar para poder participar.",
            "Importe mínimo de servicios similares que el licitador debe haber ejecutado para "
            "acreditar su solvencia técnica.",
            "Certificaciones (ISO, Esquema Nacional de Seguridad) que el licitador debe poseer "
            "para poder participar; no las que solo puntúan como criterio de adjudicación.",
        ),
        read_blocks=True,
    ),
    FieldGroup(
        "award",
        "criterios de adjudicación puntuación ponderación oferta económica juicio de valor "
        "fórmulas puntos",
        (
            Field(
                "award_criteria",
                {
                    "type": ["array", "null"],
                    "items": {
                        "type": "object",
                        "properties": {
                            "criterion": {"type": "string"},
                            "weight": {"type": ["number", "null"]},
                        },
                        "required": ["criterion", "weight"],
                    },
                },
                "Criterios de adjudicación con su ponderación en puntos. La cita es la del "
                "primer criterio.",
            ),
        ),
        rerank=("Criterios de adjudicación y su ponderación en puntos.",),
    ),
    # what the contract is and who must work on it: the decision weighs both against the
    # company ("objeto ajeno a su actividad", a team it cannot field); the feed only has a title
    FieldGroup(
        "scope",
        "objeto del contrato prestación del servicio alcance adscripción de medios personales "
        "equipo de trabajo perfiles profesionales titulación experiencia jefe de proyecto "
        "lugar de ejecución instalaciones dependencias presencial desplazamiento horario",
        (
            Field(
                "contract_object",
                {"type": ["string", "null"]},
                "Objeto del contrato en una frase, con las palabras del pliego.",
            ),
            Field(
                "required_staff",
                {"type": ["array", "null"], "items": {"type": "string"}},
                "Medios personales que el licitador debe adscribir al contrato: un elemento por "
                "perfil, con número, titulación y experiencia mínima si constan. Lista vacía con "
                "cita si el pliego dice que no se exigen; null sin cita si no aparecen.",
            ),
            # where the work is done weighs on whether a company elsewhere can do it at all:
            # labelling found it decisive in 2 of 9 tenders (FAILURES.md, 2026-11-22)
            Field(
                "execution_place",
                {"type": ["string", "null"]},
                "Dónde se presta el servicio y qué presencia exige: en las instalaciones del "
                "cliente (ciudad), del adjudicatario o en remoto; con qué frecuencia o dedicación "
                "presencial (jornada completa, horas al mes, visitas periódicas) y el plazo máximo "
                "para presentarse en el sitio si lo hay. Una frase con las palabras del pliego.",
            ),
        ),
        # one group query found the object's clause for 1 of 10 dev tenders and the place for 3 of
        # 7; a query per field: object 8/10, place 5/7, staff 4/6 on dev (heldout: object 8/10,
        # place 7/8), all fields 62% -> 83% dev, 62% -> 82% heldout (22 Nov)
        (
            (
                "objeto del contrato tiene por objeto el objeto es la contratación de definición "
                "del objeto",
                4,
            ),
            (
                "lugar de ejecución lugar de prestación se prestará se realizarán en las "
                "dependencias instalaciones sede del adjudicatario presencial remoto telemática "
                "desplazamiento",
                4,
            ),
            (
                "medios personales adscripción perfiles equipo mínimo experiencia mínima "
                "titulación",
                4,
            ),
        ),
        rerank=(
            "Objeto del contrato y alcance de las prestaciones.",
            "Frase que define el objeto del contrato.",
            "Lugar donde se prestará el servicio: instalaciones del cliente, del adjudicatario o "
            "en remoto, y la presencia exigida.",
            "Medios personales que el licitador debe adscribir al contrato: perfiles, titulación "
            "y experiencia mínima.",
        ),
    ),
)


def tool_schema(group: FieldGroup) -> dict[str, Any]:
    """JSON Schema of the `record_fields` tool for one group: {field: {value, chunk_id, quote}}."""
    return {
        "type": "object",
        "properties": {
            f.name: {
                "type": "object",
                "description": f.description,
                "properties": {
                    "value": f.value_schema,
                    "chunk_id": {"type": ["string", "null"]},
                    "quote": {"type": ["string", "null"]},
                },
                "required": ["value", "chunk_id", "quote"],
            }
            for f in group.fields
        },
        "required": [f.name for f in group.fields],
    }
