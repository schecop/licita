"""The coach loop: propose one edit, measure it on dev, keep or roll back by a fixed rule.

    baseline = measure(prompt, dev)
    repeat K times:
        edit  = coach model reads the prompt and the dev misses -> {reason, old_text, new_text}
        cand  = prompt with old_text replaced (exactly once, else the edit is rejected unmeasured)
        after = measure(cand, dev)
        keep if the KeepRule says so -> prompt = cand; every step is logged, kept or not
    at the end, once: base prompt vs final prompt on heldout -> gain with a bootstrap interval

Safety, by construction:
- the coach only ever sees dev: `run_coach` refuses a non-dev tender, and the misses it shows the
  model come from the dev measurement; `heldout_gain` refuses a non-heldout tender;
- the rule is fixed before the run and written at the top of the log with the base prompt;
- the coach edits text, not code: a small find-and-replace, so every change is a readable diff;
- the run stops when the planned budget is spent (`max_usd`).
"""

from __future__ import annotations

import difflib
import json
import random
import statistics
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from licita.coach.measure import FrozenTender, Measurement, Miss, measure
from licita.extract.extractor import PLAIN, ReadingStyle
from licita.llm.base import LLMClient, ToolSpec, UserMessage

TOOL = "propose_edit"
EDIT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reason": {"type": "string", "description": "qué fallo corrige y por qué esta edición"},
        "old_text": {
            "type": "string",
            "description": "texto literal del prompt actual a sustituir (aparece una sola "
            "vez); vacío para añadir al final",
        },
        "new_text": {"type": "string", "description": "texto nuevo"},
    },
    "required": ["reason", "old_text", "new_text"],
}
PROMPT = Path("prompts/coach.md")


@dataclass(frozen=True)
class KeepRule:
    """Fixed before the run. A candidate is kept only if, on dev:
    - the mean per-tender gain is at least `min_gain` (absolute accuracy, e.g. 0.03 = 3 points);
    - the gain is above its noise: mean - z * standard error of the paired per-tender gains > 0;
    - no field loses more than `max_field_drop`."""

    min_gain: float = 0.03
    z: float = 1.0
    max_field_drop: float = 0.05

    def judge(self, before: Measurement, after: Measurement) -> Verdict:
        b, a = before.tender_accuracy(), after.tender_accuracy()
        diffs = [a[t] - b[t] for t in b if t in a]
        gain = statistics.fmean(diffs) if diffs else 0.0
        se = statistics.stdev(diffs) / len(diffs) ** 0.5 if len(diffs) > 1 else 0.0
        fb, fa = before.field_accuracy(), after.field_accuracy()
        drops = {n: fb[n] - fa.get(n, 0.0) for n in fb if fb[n] - fa.get(n, 0.0) > 0}
        worst = max(drops.values(), default=0.0)
        why = []
        if gain < self.min_gain:
            why.append(f"gain {gain:+.3f} < {self.min_gain}")
        if gain - self.z * se <= 0:
            why.append(f"gain {gain:+.3f} within noise (z*se = {self.z * se:.3f})")
        if worst > self.max_field_drop:
            field_ = max(drops, key=lambda n: drops[n])
            why.append(f"{field_} drops {worst:.3f} > {self.max_field_drop}")
        return Verdict(not why, gain, se, drops, why)


@dataclass(frozen=True)
class Verdict:
    keep: bool
    gain: float
    se: float
    field_drops: dict[str, float]
    reasons: list[str]  # why not kept; empty when kept


@dataclass(frozen=True)
class Edit:
    reason: str
    old_text: str
    new_text: str


def apply_edit(prompt: str, edit: Edit) -> str | None:
    """The prompt with the edit applied, or None if `old_text` is not there exactly once."""
    if not edit.old_text:
        return prompt.rstrip("\n") + "\n" + edit.new_text.strip("\n") + "\n"
    if prompt.count(edit.old_text) != 1:
        return None
    return prompt.replace(edit.old_text, edit.new_text, 1)


def diff(a: str, b: str) -> str:
    return "".join(
        difflib.unified_diff(a.splitlines(True), b.splitlines(True), "before", "after", n=1)
    )


def render_misses(misses: Sequence[Miss], limit: int = 40) -> str:
    lines = []
    for m in misses[:limit]:
        lines.append(
            f"- licitación {m.tender}, campo {m.field}: "
            f"esperado {json.dumps(m.gold, ensure_ascii=False)}"
            f" | extraído {json.dumps(m.predicted, ensure_ascii=False)} "
            f"(comprobación: {m.check})"
            + (f" | cita correcta: «{m.gold_quote}»" if m.gold_quote else "")
        )
    more = f"\n(... y {len(misses) - limit} fallos más)" if len(misses) > limit else ""
    return "\n".join(lines) + more


def coach_request(prompt: str, before: Measurement, history: Sequence[dict[str, Any]]) -> str:
    tried = "\n".join(
        f"- {'MANTENIDA' if h['kept'] else 'DESCARTADA'}: {h['reason']} "
        f"({'; '.join(h['why_not']) or 'mejora'})"
        for h in history
    )
    fields = ", ".join(f"{n} {v:.0%}" for n, v in before.field_accuracy().items())
    return (
        f"Prompt de extracción actual:\n<<<\n{prompt}\n>>>\n\n"
        f"Exactitud por campo en el conjunto de desarrollo: {fields}\n\n"
        f"Fallos de la última medición:\n{render_misses(before.misses)}\n\n"
        f"Ediciones ya probadas:\n{tried or '(ninguna)'}\n\n"
        f"Propón UNA edición llamando a {TOOL}."
    )


async def propose(coach: LLMClient, system: str, request: str) -> Edit | None:
    response = await coach.complete(
        system=system,
        messages=[UserMessage(request)],
        tools=[ToolSpec(TOOL, "Propone una edición del prompt de extracción.", EDIT_SCHEMA)],
        max_tokens=2048,
    )
    call = next((c for c in response.tool_calls if c.name == TOOL), None)
    if response.stop == "max_tokens" or call is None or call.bad_arguments:
        return None
    a = call.arguments
    return Edit(str(a.get("reason", "")), str(a.get("old_text", "")), str(a.get("new_text", "")))


@dataclass
class CoachRun:
    base_prompt: str
    final_prompt: str
    baseline: Measurement
    final: Measurement
    steps: list[dict[str, Any]] = field(default_factory=list)
    stopped: str = ""


def _only(tenders: Sequence[FrozenTender], split: str) -> None:
    wrong = [t.number for t in tenders if t.split != split]
    if wrong:
        raise ValueError(f"the coach was given non-{split} tenders: {wrong}")


async def run_coach(
    coach: LLMClient,
    extraction: LLMClient,
    base_prompt: str,
    dev: Sequence[FrozenTender],
    rule: KeepRule,
    iterations: int,
    repeats: int,
    log: Path,
    spent: Callable[[], float] = lambda: 0.0,
    max_usd: float = float("inf"),
    system: str | None = None,
    mode: Literal["tool", "json"] = "tool",
    style: ReadingStyle = PLAIN,
    max_tokens: int = 8192,
) -> CoachRun:
    _only(dev, "dev")
    log.parent.mkdir(parents=True, exist_ok=True)

    def write(entry: dict[str, Any]) -> None:
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    write(
        {
            "event": "start",
            "at": datetime.now(UTC).isoformat(),
            "rule": asdict(rule),
            "iterations": iterations,
            "repeats": repeats,
            "dev": [t.number for t in dev],
            "base_prompt": base_prompt,
        }
    )
    current = await measure(extraction, base_prompt, dev, repeats, mode, max_tokens, style=style)
    baseline = current
    write(
        {
            "event": "baseline",
            "accuracy": current.accuracy,
            "noise": current.noise,
            "fields": current.field_accuracy(),
        }
    )
    prompt = base_prompt
    run = CoachRun(base_prompt, prompt, baseline, current)
    sys_prompt = system or PROMPT.read_text("utf-8")
    for step in range(1, iterations + 1):
        if spent() >= max_usd:
            run.stopped = f"budget: ${spent():.4f} >= ${max_usd}"
            break
        edit = await propose(coach, sys_prompt, coach_request(prompt, current, run.steps))
        entry: dict[str, Any] = {"event": "step", "step": step}
        if edit is None:
            entry |= {"reason": "", "kept": False, "why_not": ["the coach returned no edit"]}
        elif (cand := apply_edit(prompt, edit)) is None:
            entry |= {
                "reason": edit.reason,
                "kept": False,
                "why_not": ["old_text not found exactly once"],
                "old_text": edit.old_text,
            }
        else:
            after = await measure(extraction, cand, dev, repeats, mode, max_tokens, style=style)
            v = rule.judge(current, after)
            entry |= {
                "reason": edit.reason,
                "diff": diff(prompt, cand),
                "before": current.accuracy,
                "after": after.accuracy,
                "gain": v.gain,
                "se": v.se,
                "noise": after.noise,
                "field_drops": v.field_drops,
                "kept": v.keep,
                "why_not": v.reasons,
            }
            if v.keep:
                prompt, current = cand, after
        entry["spent_usd"] = spent()
        run.steps.append(entry)
        write(entry)
    run.final_prompt, run.final = prompt, current
    write(
        {
            "event": "end",
            "accuracy": current.accuracy,
            "kept": sum(s["kept"] for s in run.steps),
            "stopped": run.stopped,
            "final_prompt": prompt,
        }
    )
    return run


@dataclass(frozen=True)
class HeldoutGain:
    base: float
    final: float
    gain: float
    low: float  # 95% bootstrap interval of the mean paired per-tender gain
    high: float
    n: int


async def heldout_gain(
    extraction: LLMClient,
    base_prompt: str,
    final_prompt: str,
    heldout: Sequence[FrozenTender],
    repeats: int,
    seed: int = 7,
    resamples: int = 2000,
    mode: Literal["tool", "json"] = "tool",
    style: ReadingStyle = PLAIN,
    max_tokens: int = 8192,
) -> HeldoutGain:
    """Base vs final on the half the coach never saw, once, with its uncertainty."""
    _only(heldout, "heldout")
    b = await measure(extraction, base_prompt, heldout, repeats, mode, max_tokens, style=style)
    f = await measure(extraction, final_prompt, heldout, repeats, mode, max_tokens, style=style)
    bt, ft = b.tender_accuracy(), f.tender_accuracy()
    diffs = [ft[t] - bt[t] for t in bt]
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choice(diffs) for _ in diffs) for _ in range(resamples))
    return HeldoutGain(
        b.accuracy,
        f.accuracy,
        statistics.fmean(diffs),
        means[int(0.025 * resamples)],
        means[int(0.975 * resamples) - 1],
        len(diffs),
    )
