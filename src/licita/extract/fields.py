"""What the extraction reads out of the pliegos: field groups, each with its own retrieval query.

One model call per group, over the chunks retrieved for that group's query. Grouping keeps each
prompt short and on one topic (the retrieval for "solvencia" and for "criterios de adjudicación"
finds different clauses), and one call per group, not per field, keeps the cost per tender at
~5 calls. The queries are in the pliegos' own wording, because BM25 matches words.

Every field comes back as {status, chunk_id, quote, value} (E15, in production since 24 Nov):
- found, with a citation and a value;
- not_required, with a citation: the pliego says explicitly there is none ("No se exige
  clasificación");
- not_found: not in the retrieved chunks.
Before E15 the same three cases were read from the nulls ({value, chunk_id, quote}: null with a
quote = not required, null without = not found); `check_field` still reads both shapes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from licita.llm.schema import closed

NUMBER_OR_NULL: dict[str, Any] = {"type": ["number", "null"]}


def _solvency_schema(kinds: list[str]) -> dict[str, Any]:
    """Solvency as the pliego states it (ADR-0003): requirements, all mandatory, each with the
    alternatives the bidder may choose from (`licita.extract.solvency`); each criterion a kind with
    a fixed amount, an amount relative to the contract (multiple x base) or none."""
    criterion = {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": kinds},
            "text": {"type": "string"},
            "amount_eur": NUMBER_OR_NULL,
            "multiple": NUMBER_OR_NULL,
            # anyOf, not a type list with an enum: strict mode rejects that pairing ("Enum value
            # 'annual_value' does not match declared type ['string', 'null']", HTTP 400, 23 Nov)
            "base": {
                "anyOf": [
                    {"type": "string", "enum": ["annual_value", "estimated_value", "budget"]},
                    {"type": "null"},
                ]
            },
        },
        "required": ["kind", "text", "amount_eur", "multiple", "base"],
    }
    return {
        "type": ["object", "null"],
        "properties": {
            "requirements": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"alternatives": {"type": "array", "items": criterion}},
                    "required": ["alternatives"],
                },
            },
        },
        "required": ["requirements"],
    }


# the convention Pablo set on 25 Nov (E23, label 20958054): a means offered only to newly
# created companies is not a requirement of the bidder (the company is not new); a requirement
# with no figure ("capacidad crediticia suficiente") is one, as `other`, so the decision sees it
NEW_COMPANIES = (
    "Los medios previstos solo para empresas de nueva creación (sin cuentas anuales depositadas "
    "o con menos antigüedad de la que pide el medio principal) no son requisitos del licitador: "
    "no los incluyas. Un requisito sin cifra ('capacidad crediticia suficiente', 'operar con "
    "normalidad en el tráfico mercantil') sí lo es: va como other."
)

_SOLVENCY_SHAPE = (
    "Un requisito por cada exigencia que el licitador debe cumplir; dentro de cada requisito, las "
    "alternativas entre las que puede elegir ('o bien', 'alguno o algunos de los siguientes "
    "medios'). Una exigencia sin alternativa es un requisito con una sola alternativa: 'a elegir "
    "volumen de negocios o informe bancario y, de forma obligatoria, un seguro' son dos "
    "requisitos, el primero con dos alternativas. Un criterio por medio de solvencia, no por "
    "documento acreditativo, forma de acreditación ni viñeta. El personal exigido como solvencia "
    "es un solo criterio staff aunque nombre varios perfiles. No repitas una alternativa ni un "
    "requisito. El seguro que el adjudicatario debe suscribir para ejecutar el contrato no es "
    "solvencia: solo cuenta el que el licitador acredita para participar. Cada criterio lleva "
    "text, la exigencia en pocas palabras del pliego (no más de 15). amount_eur si el pliego "
    "da la cifra en euros en los fragmentos (aunque "
    "también dé la fórmula); si solo da una fórmula, o remite a otro apartado para la cifra, "
    "multiple y base ('1,5 veces el valor anual medio' = 1.5 y annual_value; 'igual o superior "
    "al valor estimado' = 1 y estimated_value; sobre el presupuesto de licitación = budget). "
    "Ignora los medios con la casilla sin marcar (☐). " + NEW_COMPANIES + " "
    "Si el pliego dice que no se exige, status "
    "not_required con su cita."
)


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
                "una prórroga de 12 son 36). Si no hay prórroga, igual a duration_months, con la "
                "cita del plazo. Si el pliego fija una fecha final en lugar de un plazo en meses, "
                "status not_found: no calcules meses desde fechas.",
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
                "Solvencia económica y financiera tal como la exige el pliego. Tipos de criterio: "
                "volumen anual de negocios = turnover, seguro de responsabilidad "
                "civil/indemnización = insurance, patrimonio neto = net_worth, otro = other. "
                + _SOLVENCY_SHAPE,
            ),
            Field(
                "technical_solvency",
                _solvency_schema(["similar_services", "works_list", "staff", "other"]),
                "Solvencia técnica o profesional tal como la exige el pliego. Tipos de criterio: "
                "importe de servicios similares = similar_services, relación de trabajos sin "
                "importe mínimo = works_list, titulación o experiencia de directivos, "
                "responsables o técnicos como medio de solvencia = staff, otro = other (por "
                "ejemplo requisitos sobre el producto o la solución ofertada). Las "
                "certificaciones de la empresa van solo en certifications, no aquí. "
                + _SOLVENCY_SHAPE,
            ),
            Field(
                "certifications",
                {"type": ["array", "null"], "items": {"type": "string"}},
                "Certificaciones de la empresa que el licitador debe poseer para poder "
                "participar, emitidas por un tercero: ISO, ENS con su categoría, niveles de "
                "partner u homologaciones del fabricante a nombre del licitador. Cada una con "
                "nombre corto y canónico, sin explicación ('ISO/IEC 27001', 'ENS categoría "
                "MEDIA', 'Partner máximo nivel del fabricante XDR'). No son certificaciones: "
                "requisitos sobre el producto o la solución ofertada (que figure en un catálogo "
                "como CCN-STIC-105, que tenga un marcado), que van en technical_solvency como "
                "other; cursos o certificaciones de las personas que se adscriben al contrato, "
                "que van en required_staff con su perfil; normas o buenas prácticas que el "
                "adjudicatario deba seguir al ejecutar el "
                "contrato ('adoptará estándares tales como...'); certificaciones que solo puntúan "
                "como criterio de adjudicación. Si el pliego dice que no se exigen, status "
                "not_required con su cita.",
            ),
            Field(
                "classification",
                {
                    "type": ["object", "null"],
                    "properties": {
                        "status": {
                            "type": "string",
                            "enum": ["required", "alternative", "not_required"],
                        },
                        "value": {"type": ["string", "null"]},
                    },
                    "required": ["status", "value"],
                },
                "Clasificación empresarial. status required si el licitador debe tenerla para "
                "participar; alternative si el pliego la admite en sustitución de la solvencia "
                "económica y técnica ('podrá acreditar su solvencia mediante clasificación', "
                "'en sustitución de la solvencia'), aunque indique grupo y categoría. value: "
                "grupo, subgrupo y categoría si constan. Si el pliego dice que no se exige, status "
                "del campo not_required con su cita; si no la menciona, not_found.",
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
                "Personal que el licitador se compromete a dedicar a la ejecución del contrato: "
                "adscripción de medios personales, equipo mínimo, perfiles con número, titulación "
                "o experiencia que deben trabajar en el contrato. Un elemento por perfil, con "
                "número, titulación y experiencia mínima si constan. No es personal: (a) la "
                "titulación o experiencia de directivos o responsables pedida como medio de "
                "solvencia técnica (va en technical_solvency como staff); (b) horas o perfiles "
                "que solo aparecen en el desglose del presupuesto, sin obligación de "
                "adscribirlos; (c) la mera designación de un responsable del contrato sin "
                "requisitos de perfil. Si el pliego dice que no se exigen, status not_required "
                "con su cita; si no aparecen, not_found.",
            ),
            # where the work is done weighs on whether a company elsewhere can do it at all:
            # labelling found it decisive in 2 of 9 tenders (FAILURES.md, 2026-11-22)
            Field(
                "execution_place",
                {"type": ["string", "null"]},
                "Dónde se presta el servicio y qué presencia exige: en las instalaciones del "
                "cliente (ciudad), del adjudicatario o en remoto; con qué frecuencia o dedicación "
                "presencial (jornada completa, horas al mes, visitas periódicas) y el plazo máximo "
                "para presentarse en el sitio si lo hay. Una frase con las palabras del pliego. "
                "Si el pliego dice que se presta en remoto o en las instalaciones del "
                "adjudicatario, ese es el valor. Si el pliego no dice dónde se presta, status "
                "not_found: nunca escribas como valor que el pliego no lo indica.",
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


STATUSES = ["found", "not_required", "not_found"]


def tool_schema(group: FieldGroup, status: bool = False) -> dict[str, Any]:
    """JSON Schema of the `record_fields` tool for one group: {field: {value, chunk_id, quote}},
    closed for strict tool use. chunk_id and quote are plain strings, "" when there is nothing to
    cite: as nullable they put the solvency group at 19 union-typed parameters, over strict
    mode's cap of 16 (licita.llm.schema); the citation check reads "" as no citation.

    `status` (E15, 23 Nov): each field opens with what the pliego says of it, found /
    not_required / not_found, then the citation, then the value. The three cases were a
    convention on nulls (null with a quote = not required, null without = not found) the model
    had to infer; and strict mode emits properties in schema order when all are required, so the
    model commits to where the clause is before it writes what it says."""
    if status:
        per_field = {
            "status": {"type": "string", "enum": STATUSES},
            "chunk_id": {"type": "string"},
            "quote": {"type": "string"},
        }
    else:
        per_field = {"chunk_id": {"type": "string"}, "quote": {"type": "string"}}
    return closed(
        {
            "type": "object",
            "properties": {
                f.name: {
                    "type": "object",
                    "description": f.description,
                    "properties": (
                        {**per_field, "value": f.value_schema}
                        if status
                        else {"value": f.value_schema, **per_field}
                    ),
                    "required": (
                        [*per_field, "value"] if status else ["value", "chunk_id", "quote"]
                    ),
                }
                for f in group.fields
            },
            "required": [f.name for f in group.fields],
        }
    )
