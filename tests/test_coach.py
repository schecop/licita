"""The coach loop keeps its promises: dev only, rule fixed beforehand, every step logged."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from licita.coach.loop import Edit, KeepRule, apply_edit, heldout_gain, run_coach
from licita.coach.measure import FrozenTender, Measurement, measure
from licita.documents.chunk import Chunk
from licita.evals.labels import FieldLabel, Label, Where
from licita.llm.base import LLMResponse
from licita.llm.scripted import Request, ScriptedLLM, call, calls
from licita.retrieval.hybrid import Hit

TEXT = "El presupuesto base de licitación asciende a 100.000 euros, IVA excluido."
HINT = "PISTA: el presupuesto base es el importe sin IVA."


def tender(number: str, split: str) -> FrozenTender:
    chunk = Chunk("PCAP:p1:0", "PCAP", 1, TEXT)
    label = Label(
        entry_id=f"https://x/{number}",
        title=f"t{number}",
        split=split,
        status="draft",
        fields={
            "budget_eur": FieldLabel(
                value=100000,
                where=Where(doc="PCAP", page=1, quote="asciende a 100.000 euros"),
                checked="confirmed",
            )
        },
    )
    return FrozenTender(label, {"economics": [Hit(chunk, 0.0, 1, 1)]}, {chunk.id: chunk})


def extractor(req: Request) -> LLMResponse:
    """Right only when the system prompt carries the hint."""
    right = HINT in req.system
    asked = req.tools[0].input_schema["required"]
    args: dict[str, Any] = {n: {"value": None, "chunk_id": None, "quote": None} for n in asked}
    args["budget_eur"] = {
        "value": 100000 if right else 121000,
        "chunk_id": "PCAP:p1:0",
        "quote": "asciende a 100.000 euros",
    }
    return calls(("record_fields", args))


def coach_says(old: str, new: str, reason: str = "regla general") -> LLMResponse:
    return call("propose_edit", reason=reason, old_text=old, new_text=new)


DEV = [tender("111", "dev"), tender("222", "dev")]
HELD = [tender("999", "heldout")]
RULE = KeepRule(min_gain=0.03, z=1.0, max_field_drop=0.05)


def _run(coach: ScriptedLLM, ext: ScriptedLLM, log: Path, **kw: Any) -> Any:
    return asyncio.run(
        run_coach(
            coach,
            ext,
            "Extrae los campos.",
            DEV,
            RULE,
            kw.pop("iterations", 1),
            2,
            log,
            system="s",
            **kw,
        )
    )


def test_an_edit_that_helps_on_dev_is_kept_and_logged(tmp_path: Path) -> None:
    coach = ScriptedLLM([coach_says("", HINT)])
    run = _run(coach, ScriptedLLM([extractor] * 100), tmp_path / "log.jsonl")
    assert run.baseline.accuracy == 0.0 and run.final.accuracy == 1.0
    assert HINT in run.final_prompt and run.steps[0]["kept"]
    events = [json.loads(line) for line in (tmp_path / "log.jsonl").read_text("utf-8").splitlines()]
    assert [e["event"] for e in events] == ["start", "baseline", "step", "end"]
    assert events[0]["rule"] == {"min_gain": 0.03, "z": 1.0, "max_field_drop": 0.05}  # fixed first
    assert "+PISTA" in events[2]["diff"] and events[2]["reason"] == "regla general"
    assert events[2]["gain"] == pytest.approx(1.0)


def test_an_edit_that_does_not_help_is_rolled_back_with_the_reason(tmp_path: Path) -> None:
    coach = ScriptedLLM([coach_says("", "Sé preciso.")])
    run = _run(coach, ScriptedLLM([extractor] * 100), tmp_path / "log.jsonl")
    assert not run.steps[0]["kept"] and run.final_prompt == "Extrae los campos."
    assert any("gain" in w for w in run.steps[0]["why_not"])


def test_an_edit_whose_old_text_is_not_there_is_rejected_unmeasured(tmp_path: Path) -> None:
    ext = ScriptedLLM([extractor] * 100)
    run = _run(ScriptedLLM([coach_says("texto que no existe", HINT)]), ext, tmp_path / "log.jsonl")
    assert run.steps[0]["why_not"] == ["old_text not found exactly once"]
    assert len(ext.requests) == 2 * 2  # the baseline only: 2 tenders x 2 repeats x 1 group


def test_the_coach_only_ever_sees_dev(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="non-dev"):
        asyncio.run(
            run_coach(ScriptedLLM([]), ScriptedLLM([]), "p", DEV + HELD, RULE, 1, 1, tmp_path / "l")
        )
    coach = ScriptedLLM([coach_says("", "a"), coach_says("", "b")])
    _run(coach, ScriptedLLM([extractor] * 100), tmp_path / "log.jsonl", iterations=2)
    seen = " ".join(m.content for r in coach.requests for m in r.messages)  # type: ignore[union-attr]
    assert "111" in seen and "999" not in seen  # dev misses shown, heldout never


def test_heldout_gain_refuses_dev_and_reports_an_interval() -> None:
    with pytest.raises(ValueError, match="non-heldout"):
        asyncio.run(heldout_gain(ScriptedLLM([]), "a", "b", DEV, 1))
    g = asyncio.run(
        heldout_gain(ScriptedLLM([extractor] * 100), "Extrae.", "Extrae. " + HINT, HELD, 2)
    )
    assert (g.base, g.final, g.gain, g.n) == (0.0, 1.0, 1.0, 1)
    assert g.low <= g.gain <= g.high


def test_the_run_stops_when_the_budget_is_spent(tmp_path: Path) -> None:
    run = _run(
        ScriptedLLM([]),
        ScriptedLLM([extractor] * 100),
        tmp_path / "l",
        spent=lambda: 2.0,
        max_usd=1.0,
    )
    assert run.steps == [] and run.stopped.startswith("budget")


def test_the_rule_blocks_a_gain_that_costs_a_field_too_much() -> None:
    before = Measurement({"1": {"a": 0.0, "b": 1.0}, "2": {"a": 0.0, "b": 1.0}}, [0.5, 0.5])
    after = Measurement({"1": {"a": 1.0, "b": 0.5}, "2": {"a": 1.0, "b": 0.5}}, [0.75, 0.75])
    v = RULE.judge(before, after)
    assert v.gain == pytest.approx(0.25) and not v.keep
    assert v.field_drops == {"b": 0.5} and "b drops" in v.reasons[0]


def test_apply_edit_needs_the_old_text_exactly_once() -> None:
    assert apply_edit("uno dos uno", Edit("r", "dos", "tres")) == "uno tres uno"
    assert apply_edit("uno dos uno", Edit("r", "uno", "x")) is None
    assert apply_edit("uno", Edit("r", "", "dos")) == "uno\ndos\n"


def test_measure_counts_repeats_and_noise() -> None:
    m = asyncio.run(measure(ScriptedLLM([extractor] * 100), "Extrae.", DEV, repeats=3))
    assert m.repeat_accuracy == [0.0, 0.0, 0.0] and m.noise == 0.0
    assert [x.field for x in m.misses] == ["budget_eur", "budget_eur"]
