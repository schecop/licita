"""The rewritten coach (24 Nov, ADR-0007): it diagnoses before it edits, edits a field's spec,
measures in stages with an exact early stop, keeps a variant only on a stable fix with no harm,
and leaves to a person what is not its to fix."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from licita.coach.measure import Measurement
from licita.coach.specs_loop import (
    RULE_E20,
    CellRule,
    combine,
    heldout_gain,
    leaks,
    ngrams,
    run_spec_coach,
    simulate,
)
from licita.extract.specs import apply_specs, description, load_specs
from licita.llm.base import LLMResponse
from licita.llm.scripted import Request, ScriptedLLM, call, calls
from tests.test_coach import DEV, HELD, tender

HINT = "PISTA: el importe sin IVA."


def extractor(req: Request) -> LLMResponse:
    """Right only when budget_eur's spec, as the model reads it in the tool schema, has the hint."""
    props = req.tools[0].input_schema["properties"]
    right = HINT in props["budget_eur"]["description"]
    args: dict[str, Any] = {n: {"value": None, "chunk_id": "", "quote": ""} for n in props}
    args["budget_eur"] = {
        "value": 100000 if right else 121000,
        "chunk_id": "PCAP:p1:0",
        "quote": "asciende a 100.000 euros",
    }
    return calls(("record_fields", args))


def _m(cells: dict[str, float], repeats: int = 4) -> Measurement:
    return Measurement({t: {"budget_eur": v} for t, v in cells.items()}, [0.0] * repeats)


def test_a_cell_is_fixed_when_stably_right_and_broken_when_stably_wrong() -> None:
    """The cell arithmetic, on the 24 Nov rule (E20) whose thresholds are 2 and 3 of 4."""
    rule = RULE_E20
    base = _m({"a": 0.0, "b": 1.0, "c": 0.5})
    v = rule.judge(base, _m({"a": 0.75, "b": 1.0, "c": 0.0}), ["budget_eur"])
    assert v.keep and v.fixed == [("a", "budget_eur")] and v.broken == []  # c was flaky: ignored
    v = rule.judge(base, _m({"a": 1.0, "b": 0.5, "c": 1.0}), ["budget_eur"])
    assert not v.keep and v.broken == [("b", "budget_eur")]  # one fix does not pay for a break
    # 0/4 -> 2/4 is not a fix (a coin flip); 2/4 in the baseline counts as wrong, so 2/4 -> 4/4 is
    assert not rule.judge(base, _m({"a": 0.5, "b": 1.0, "c": 0.5}), ["budget_eur"]).keep
    assert rule.judge(base, _m({"a": 0.0, "b": 1.0, "c": 1.0}), ["budget_eur"]).fixed == [
        ("c", "budget_eur")
    ]


def test_the_early_stop_is_exact() -> None:
    """After 2 of 4 repeats: stop only when no outcome of the last 2 could pass (E20 rule)."""
    rule = RULE_E20
    base = _m({"a": 0.0, "b": 1.0})
    # a right cell wrong in both first repeats can end at most 2/4: broken whatever follows
    assert rule.hopeless(base, _m({"a": 1.0, "b": 0.0}, 2), ["budget_eur"])
    # the wrong cell still wrong twice can end at most 2/4: it cannot reach 3/4
    assert rule.hopeless(base, _m({"a": 0.0, "b": 1.0}, 2), ["budget_eur"])
    # one right of two can still end 3/4: go on
    assert rule.hopeless(base, _m({"a": 0.5, "b": 1.0}, 2), ["budget_eur"]) == []
    both = combine(_m({"a": 0.5, "b": 1.0}, 2), 2, _m({"a": 1.0, "b": 1.0}, 2), 2)
    assert both.per_tender["a"]["budget_eur"] == 0.75


def test_a_spec_overlay_changes_only_its_field() -> None:
    groups = apply_specs({"budget_eur": "otra descripción"})
    fields = {f.name: f.description for g in groups for f in g.fields}
    assert fields["budget_eur"] == "otra descripción"
    assert fields["estimated_value_eur"] == description("estimated_value_eur")
    # production: only reviewed overlays (E23: technical solvency, adopted by Pablo on 25 Nov)
    assert set(load_specs()) == {"technical_solvency"}


def _coach() -> ScriptedLLM:
    diagnosis = call(
        "diagnose",
        clusters=[
            {
                "field": "budget_eur",
                "pattern": "lee el importe con IVA",
                "kind": "spec",
                "tenders": ["111", "222"],
                "evidence": "la especificación no dice que el importe va sin IVA",
            },
            {
                "field": "required_staff",
                "pattern": "la etiqueta contradice el fragmento",
                "kind": "label_doubt",
                "tenders": ["111"],
                "evidence": "el fragmento lista perfiles; la etiqueta dice que no hay",
            },
        ],
    )
    variants = call(
        "propose_specs",
        variants=[
            {"kind": "rule", "reason": "sin la pista", "description": "Presupuesto, en euros."},
            {"kind": "rule", "reason": "con la pista", "description": f"Presupuesto. {HINT}"},
        ],
    )
    return ScriptedLLM([diagnosis, variants])


def test_the_coach_keeps_the_variant_that_fixes_and_reports_what_is_not_its(
    tmp_path: Path,
) -> None:
    ext = ScriptedLLM([extractor] * 40)
    log = tmp_path / "coach.jsonl"
    run = asyncio.run(run_spec_coach(_coach(), ext, "Extrae.", DEV, CellRule(), log))
    assert run.baseline.accuracy == 0.0 and run.final.accuracy == 1.0
    assert HINT in run.final_specs["budget_eur"]
    assert run.changed_groups == {"economics"}
    lines = [json.loads(x) for x in log.read_text("utf-8").splitlines()]
    assert lines[0]["event"] == "start" and lines[0]["rule"]["min_fixed"] == 1  # rule first
    variants = [x for x in lines if x["event"] == "variant"]
    assert variants[0]["kept"] is False and variants[0]["stage"] == 1  # stopped after 2 repeats
    good = variants[1]
    assert good["kept"] is True and good["stage"] == 3  # passed, then confirmed on fresh repeats
    assert good["fixed"] == ["111/budget_eur", "222/budget_eur"]
    placebo = variants[2]
    assert placebo["kind"] == "placebo" and placebo["kept"] is False  # the A/A control
    assert lines[1]["cells"] == {"111/budget_eur": 0.0, "222/budget_eur": 0.0}  # base per cell
    end = lines[-1]
    assert [c["kind"] for c in end["for_a_person"]] == ["label_doubt"]  # reported, not acted on
    assert end["kept"] == ["budget_eur"] and end["placebo_kept"] == []
    # one group each time: baseline 8 x 2 tenders; the bad variant 2 x 2 (stopped); the good one
    # 4 x 2 + confirmation 4 x 2; the placebo 2 x 2 (stopped: nothing it can fix)
    assert len(ext.requests) == 16 + 4 + 16 + 4


def test_the_hardened_rule_rejects_chance_and_the_e20_rule_did_not() -> None:
    """A/A (25 Nov, E21): three variants identical to the baseline, the same probabilities,
    so any keep is noise. Solvency-like group: solid, flaky and wrong cells."""
    p = {("t0", "a"): 1.0, ("t1", "a"): 0.5, ("t2", "a"): 0.3, ("t3", "a"): 0.75}
    p |= {("t0", "b"): 1.0, ("t1", "b"): 0.6, ("t2", "b"): 0.75, ("t3", "b"): 1.0}
    e20 = simulate(RULE_E20, p, "a", [p, p, p], trials=1500, seed=4).keep_rate
    now = simulate(CellRule(), p, "a", [p, p, p], trials=1500, seed=4).keep_rate
    assert e20 > 0.15 and now < 0.02
    # and it still sees a real fix: the 0.3 cell to 1.0
    fixed = p | {("t2", "a"): 1.0}
    assert simulate(CellRule(), p, "a", [fixed], trials=1500, seed=5).keep_rate > 0.5


def test_a_variant_copying_dev_pliegos_is_caught_by_code() -> None:
    dev = ngrams(["El adjudicatario asignará el personal indicado en su oferta sin sustituirlo."])
    copy = "No son perfiles: asignará el personal indicado en su oferta sin sustituirlo nunca."
    # the first 8-word run shared with the pliego, folded (no accents, lower case)
    assert (
        leaks(copy, "Personal adscrito.", dev) == "asignara el personal indicado en su oferta sin"
    )
    assert leaks("Una obligación genérica de asignar personal no es un perfil.", "", dev) is None
    # text already in the current spec is not a new copy
    assert leaks(copy, copy, dev) is None


def test_the_coach_never_sees_heldout(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="non-dev"):
        asyncio.run(
            run_spec_coach(
                _coach(), ScriptedLLM([]), "x", [*DEV, *HELD], CellRule(), tmp_path / "l"
            )
        )
    with pytest.raises(ValueError, match="non-heldout"):
        asyncio.run(heldout_gain(ScriptedLLM([]), "x", {}, {}, DEV, {"economics"}, 1))


def test_the_heldout_gain_is_measured_on_the_changed_groups_only() -> None:
    ext = ScriptedLLM([extractor] * 4)
    held = [tender("999", "heldout"), tender("998", "heldout")]
    g = asyncio.run(
        heldout_gain(ext, "x", {}, {"budget_eur": f"P. {HINT}"}, held, {"economics"}, 1)
    )
    assert (g.base, g.final, g.gain, g.n) == (0.0, 1.0, 1.0, 2)
    assert len(ext.requests) == 4  # 2 tenders x 1 group x (base + final)


def test_the_coach_reads_the_labellers_note_for_dev_misses() -> None:
    """E20b: both label doubts of the first run were right labels whose notes explained them."""
    from licita.coach.measure import measure
    from licita.coach.specs_loop import render_miss

    t = tender("111", "dev")
    note = "Solo a) está marcada en la página renderizada; b) y c) no."
    gold = t.label.fields["budget_eur"].model_copy(update={"note": note})
    label = t.label.model_copy(update={"fields": {"budget_eur": gold}})
    t = type(t)(label, t.hits, t.chunks)
    m = asyncio.run(measure(ScriptedLLM([extractor]), "x", [t], repeats=1))
    [miss] = m.misses
    assert miss.label_note == note
    assert note in render_miss(miss, 0.0, 1)


def test_what_is_not_the_coachs_goes_to_a_person_and_is_never_edited(tmp_path: Path) -> None:
    """Hand-offs (label, schema, PDF reading, scorer) are reported, never worked on."""
    from licita.coach.specs_loop import DIAGNOSE_SCHEMA, FOR_A_PERSON

    kinds = DIAGNOSE_SCHEMA["properties"]["clusters"]["items"]["properties"]["kind"]["enum"]
    assert set(FOR_A_PERSON) <= set(kinds) and "scoring" in FOR_A_PERSON
    diagnosis = call(
        "diagnose",
        clusters=[
            {
                "field": "budget_eur",
                "pattern": "mismo valor, otro formato",
                "kind": "scoring",
                "tenders": ["111"],
                "evidence": "el modelo da la misma cifra; la comparación no la reconoce",
            }
        ],
    )
    ext = ScriptedLLM([extractor] * 16)
    log = tmp_path / "coach.jsonl"
    run = asyncio.run(run_spec_coach(ScriptedLLM([diagnosis]), ext, "x", DEV, CellRule(), log))
    assert run.steps == [] and run.final_specs == {}  # nothing proposed, nothing edited
    end = json.loads(log.read_text("utf-8").splitlines()[-1])
    assert [c["kind"] for c in end["for_a_person"]] == ["scoring"]
