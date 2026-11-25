"""The coach, rewritten (24 Nov, ADR-0007): diagnose, propose variants, measure in stages, keep or
roll back by a fixed rule, then heldout once.

    baseline = measure(every group, dev, 4 repeats)
    clusters = coach diagnoses the dev misses: spec | label_doubt | schema_gap | retrieval | noise
    for each `spec` cluster (at most `max_clusters`):
        variants = coach proposes 2-3 of different kinds (rule, counterexample, rewrite), each the
                   field's whole description
        for each variant: re-extract only the field's group on dev, 2 repeats; stop if the rule
                   can no longer pass (exact: see `CellRule.hopeless`); else 2 more repeats; judge
        keep the variant that fixes most cells, if any passes
    label doubts and schema gaps are reported, never acted on
    at the end, once: base specs vs final specs on heldout, the changed groups, with an interval

What changed from the first rewrite (22 Nov, `licita.coach.loop`, kept for its tests), and why:
- it edited `prompts/extraction.md` (six generic rules); the field rules live in each field's
  description, now data (`licita.extract.specs`): the coach edits those;
- it saw "expected X, got Y" only; now it sees the passage the model cited, the passage that
  holds the labelled quote and whether the model was shown it, and how the pipeline works;
- it had to edit; now it first says what is not its to fix (a doubtful label, a value the
  schema cannot hold, a retrieval miss) and those go to a person or to code;
- its rule asked +3 points of mean per-tender accuracy over all fields: one fixed cell is ~1
  point, so even a perfect one-field fix could not pass. The rule now counts cells.

Safety: dev only (`_only`); the rule fixed before the run and written first in the log; edits are
text in a YAML overlay, never code; the run stops at `max_usd`; the heldout is measured once.
"""

from __future__ import annotations

import json
import random
import re
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from licita.coach.measure import FrozenTender, Measurement, Miss, measure
from licita.extract.extractor import PLAIN, ReadingStyle
from licita.extract.fields import GROUPS
from licita.extract.specs import Specs, apply_specs, description, group_of
from licita.llm.base import LLMClient, ToolSpec, UserMessage
from licita.llm.schema import closed
from licita.retrieval.text import fold

PROMPTS = Path("prompts")
FIELDS = [f.name for g in GROUPS for f in g.fields]
KINDS = [
    "spec",
    "label_doubt",
    "schema_gap",
    "parsing",
    "scoring",
    "retrieval",
    "model_noise",
]
# what the coach hands to a person, never acts on: a label, the schema, the PDF reading, the
# scorer. Measured on 25 Nov (E20b): hand-offs are the outputs no keep rule checks
FOR_A_PERSON = ("label_doubt", "schema_gap", "parsing", "scoring")
VARIANT_KINDS = ["rule", "counterexample", "rewrite"]

DIAGNOSE_SCHEMA = closed(
    {
        "type": "object",
        "properties": {
            "clusters": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "field": {"type": "string", "enum": FIELDS},
                        "pattern": {"type": "string"},
                        "kind": {"type": "string", "enum": KINDS},
                        "tenders": {"type": "array", "items": {"type": "string"}},
                        "evidence": {"type": "string"},
                    },
                    "required": ["field", "pattern", "kind", "tenders", "evidence"],
                },
            }
        },
        "required": ["clusters"],
    }
)
PROPOSE_SCHEMA = closed(
    {
        "type": "object",
        "properties": {
            "variants": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "kind": {"type": "string", "enum": VARIANT_KINDS},
                        "reason": {"type": "string"},
                        "description": {"type": "string"},
                    },
                    "required": ["kind", "reason", "description"],
                },
            }
        },
        "required": ["variants"],
    }
)


# --- the rule ---------------------------------------------------------------------------------


Cell = tuple[str, str]  # (tender, field)


@dataclass(frozen=True)
class CellRule:
    """Fixed before the run. A cell is one tender's field; its share is the fraction of repeats
    that got it right. A variant is kept only if, on dev, in its group:
    - it fixes at least `min_fixed` cells of the field it edited: wrong in the baseline (share
      <= `wrong_at`, 3 of 8) and right in at least `fixed_at` of its repeats (4 of 4);
    - it breaks at most `max_broken`: solid in the baseline (share >= `right_at`, 8 of 8) and
      right in at most `broken_at` of its repeats (2 of 4);
    - the fixes hold, and nothing breaks, on `confirm` fresh repeats (4 of 4 again).
    Hardened on 25 Nov against an A/A simulation (`simulate`, scripts/aa_simulation.py) on the
    solvency group: a placebo kept 0.5% of the time (the 24 Nov rule, `RULE_E20`: 36%), a
    harmful change 1.9%, a real fix 50-75%. With 10 dev tenders it misses half the real fixes:
    the price of never keeping noise. The heldout, measured once, is the test."""

    wrong_at: float = 3 / 8
    fixed_at: float = 1.0
    right_at: float = 1.0
    broken_at: float = 0.5
    min_fixed: int = 1
    max_broken: int = 0
    first: int = 2  # repeats of the first stage
    repeats: int = 4  # repeats in total
    # the baseline's repeats (0: same as a variant's). The baseline is measured once and judged
    # against by every variant, so its noise is shared: an unlucky baseline made all three
    # economic variants "fix" the same cell in E20. More repeats there cost once per run.
    base_repeats: int = 8
    # a fix counts only in the field the variant edited (25 Nov, after E20: three economic
    # variants each "fixed" a technical-solvency cell); breaks count in every field of the group
    target_only: bool = True
    # a variant that passes is measured again with fresh repeats and must fix the same cells
    # (>= `fixed_at` again) and break none: 3 variants per pattern are 3 chances for noise to
    # pass, and a chance result rarely repeats; costs only when a variant passes (0: off)
    confirm: int = 4

    @property
    def baseline_repeats(self) -> int:
        return self.base_repeats or self.repeats

    def _fixable(self, cell: Cell, target: str | None) -> bool:
        return not self.target_only or target is None or cell[1] == target

    def confirmed(
        self,
        base: Measurement,
        again: Measurement,
        names: Sequence[str],
        fixed: Sequence[Cell],
    ) -> list[str]:
        """Why the fresh repeats do not confirm a passing variant (empty: confirmed)."""
        cells = _cells(again, names)
        lost = [c for c in fixed if cells.get(c, 0.0) < self.fixed_at]
        broken = [
            c
            for c, b in _cells(base, names).items()
            if b >= self.right_at and cells.get(c, 1.0) <= self.broken_at
        ]
        why = []
        if lost:
            why.append(f"not fixed again: {', '.join('/'.join(c) for c in lost)}")
        if len(broken) > self.max_broken:
            why.append(f"breaks on confirmation: {', '.join('/'.join(c) for c in broken)}")
        return why

    def judge(
        self,
        base: Measurement,
        cand: Measurement,
        names: Sequence[str],
        target: str | None = None,
    ) -> CellVerdict:
        fixed, broken = [], []
        for cell, b in _cells(base, names).items():
            c = _cells(cand, names).get(cell)
            if c is None:
                continue
            if b <= self.wrong_at and c >= self.fixed_at and self._fixable(cell, target):
                fixed.append(cell)
            if b >= self.right_at and c <= self.broken_at:
                broken.append(cell)
        why = []
        if len(fixed) < self.min_fixed:
            why.append(f"fixes {len(fixed)} cells < {self.min_fixed}")
        if len(broken) > self.max_broken:
            why.append(f"breaks {len(broken)}: {', '.join('/'.join(c) for c in broken)}")
        return CellVerdict(not why, fixed, broken, why)

    def hopeless(
        self,
        base: Measurement,
        first: Measurement,
        names: Sequence[str],
        target: str | None = None,
    ) -> list[str]:
        """After the first stage: reasons the variant can no longer pass whatever the remaining
        repeats give (exact, not a guess): a right cell already wrong too often to stay right,
        or no wrong cell that can still reach `fixed_at`."""
        left = self.repeats - self.first
        cand = _cells(first, names)
        broken, can_fix = [], 0
        for cell, b in _cells(base, names).items():
            if cell not in cand:
                continue
            got = round(cand[cell] * self.first)
            best = (got + left) / self.repeats
            if b >= self.right_at and best <= self.broken_at:
                broken.append(cell)
            if b <= self.wrong_at and best >= self.fixed_at and self._fixable(cell, target):
                can_fix += 1
        why = []
        if len(broken) > self.max_broken:
            why.append(f"already breaks {', '.join('/'.join(c) for c in broken)}")
        if can_fix < self.min_fixed:
            why.append("no wrong cell can still be fixed")
        return why


# the rule of the first run (24 Nov, E20), for the record and the A/A comparison: 2 of 4 counted
# as wrong, fixes counted in any field, one shared 4-repeat baseline, no confirmation
RULE_E20 = CellRule(
    wrong_at=0.5,
    fixed_at=0.75,
    right_at=0.75,
    broken_at=0.5,
    base_repeats=0,
    target_only=False,
    confirm=0,
)


@dataclass(frozen=True)
class CellVerdict:
    keep: bool
    fixed: list[Cell]
    broken: list[Cell]
    reasons: list[str]


# --- the rule tested against chance (A/A) ---------------------------------------------------


def _draw(p: Mapping[Cell, float], repeats: int, rng: random.Random) -> Measurement:
    """One measurement of `repeats` runs, each cell right with its probability."""
    per: dict[str, dict[str, float]] = {}
    for (t, n), q in p.items():
        per.setdefault(t, {})[n] = sum(rng.random() < q for _ in range(repeats)) / repeats
    return Measurement(per, [0.0] * repeats)


@dataclass(frozen=True)
class SimResult:
    keep_rate: float  # share of trials where at least one variant was kept
    trials: int
    variants: int


def simulate(
    rule: CellRule,
    base_p: Mapping[Cell, float],
    target: str,
    variants_p: Sequence[Mapping[Cell, float]],
    trials: int = 4000,
    seed: int = 0,
) -> SimResult:
    """How often the loop would keep something, run through the real `hopeless` and `judge`:
    each trial draws one baseline (shared by every variant, as in `run_spec_coach`), then each
    variant's first stage and, unless hopeless, its second. A/A: every variant's probabilities
    equal the baseline's, so any keep is noise; the rate is the rule's false-keep rate. A/B: a
    variant with a real effect; the rate is the rule's power."""
    rng = random.Random(seed)
    names = sorted({n for _, n in base_p})
    kept = 0
    for _ in range(trials):
        base = _draw(base_p, rule.baseline_repeats, rng)
        for vp in variants_p:
            first = _draw(vp, rule.first, rng)
            if rule.hopeless(base, first, names, target):
                continue
            rest = _draw(vp, rule.repeats - rule.first, rng)
            full = combine(first, rule.first, rest, rule.repeats - rule.first)
            verdict = rule.judge(base, full, names, target)
            if not verdict.keep:
                continue
            if rule.confirm:
                again = _draw(vp, rule.confirm, rng)
                if rule.confirmed(base, again, names, verdict.fixed):
                    continue
            kept += 1
            break
    return SimResult(kept / trials, trials, len(variants_p))


def _cells(m: Measurement, names: Sequence[str]) -> dict[Cell, float]:
    return {(t, n): v for t, fs in m.per_tender.items() for n, v in fs.items() if n in names}


def combine(a: Measurement, ra: int, b: Measurement, rb: int) -> Measurement:
    """Two measurements of the same thing, `ra` and `rb` repeats, as one of `ra + rb`."""
    per: dict[str, dict[str, float]] = {}
    for t in a.per_tender:
        per[t] = {
            n: (v * ra + b.per_tender.get(t, {}).get(n, v) * rb) / (ra + rb)
            for n, v in a.per_tender[t].items()
        }
    seen = {(m.tender, m.field) for m in b.misses}
    misses = list(b.misses) + [m for m in a.misses if (m.tender, m.field) not in seen]
    return Measurement(per, a.repeat_accuracy + b.repeat_accuracy, misses)


def merge(base: Measurement, cand: Measurement, names: Sequence[str]) -> Measurement:
    """`base` with the cells of `names` taken from `cand` (the group a kept variant changed)."""
    per = {
        t: {n: (cand.per_tender.get(t, {}).get(n, v) if n in names else v) for n, v in fs.items()}
        for t, fs in base.per_tender.items()
    }
    misses = [m for m in base.misses if m.field not in names] + [
        m for m in cand.misses if m.field in names
    ]
    return Measurement(per, base.repeat_accuracy, misses)


# --- the coach's two calls --------------------------------------------------------------------


@dataclass(frozen=True)
class Cluster:
    field: str
    pattern: str
    kind: str
    tenders: list[str]
    evidence: str


@dataclass(frozen=True)
class Variant:
    kind: str
    reason: str
    description: str


def render_miss(m: Miss, share: float, repeats: int) -> str:
    lines = [
        f"### licitación {m.tender} · campo {m.field} · acertó {round(share * repeats)} de "
        f"{repeats} repeticiones",
        f"- esperado: {json.dumps(m.gold, ensure_ascii=False)}",
        f"- extraído (una repetición fallida): {json.dumps(m.predicted, ensure_ascii=False)} "
        f"(comprobación de la cita: {m.check})",
    ]
    if m.predicted_quote:
        lines.append(f"- cita del modelo: «{m.predicted_quote}»")
    if m.predicted_passage:
        lines.append(f"- fragmento que citó el modelo:\n<<<\n{m.predicted_passage}\n>>>")
    if m.gold_quote:
        shown = {True: "sí", False: "NO", None: "no se encontró en ningún fragmento"}[m.shown]
        lines.append(f"- cita correcta: «{m.gold_quote}» (¿el modelo vio su fragmento? {shown})")
    if m.gold_passage and m.gold_passage != m.predicted_passage:
        lines.append(f"- fragmento de la cita correcta:\n<<<\n{m.gold_passage}\n>>>")
    if m.label_note:
        lines.append(f"- nota de quien etiquetó (por qué la etiqueta dice esto): {m.label_note}")
    return "\n".join(lines)


def _wrong(m: Measurement, right_at: float) -> list[tuple[Miss, float]]:
    """The misses of cells not reliably right, worst first."""
    shares = {(t, n): v for t, fs in m.per_tender.items() for n, v in fs.items()}
    out = [(x, shares.get((x.tender, x.field), 0.0)) for x in m.misses]
    return sorted((p for p in out if p[1] < right_at), key=lambda p: (p[1], p[0].field))


def diagnose_request(m: Measurement, specs: Specs, repeats: int, right_at: float) -> str:
    wrong = _wrong(m, right_at)
    fields = sorted({x.field for x, _ in wrong})
    spec_text = "\n\n".join(f"## {n}\n{description(n, specs)}" for n in fields)
    misses = "\n\n".join(render_miss(x, s, repeats) for x, s in wrong)
    acc = ", ".join(f"{n} {v:.0%}" for n, v in m.field_accuracy().items())
    return (
        f"Exactitud por campo en desarrollo: {acc}\n\n"
        f"Especificación actual de los campos con fallos:\n\n{spec_text}\n\n"
        f"Fallos ({len(wrong)} casillas):\n\n{misses}\n\nLlama a diagnose."
    )


def propose_request(
    c: Cluster,
    m: Measurement,
    specs: Specs,
    repeats: int,
    right_at: float,
    tried: Sequence[Mapping[str, Any]],
    n: int,
) -> str:
    wrong = [(x, s) for x, s in _wrong(m, right_at) if x.field == c.field]
    misses = "\n\n".join(render_miss(x, s, repeats) for x, s in wrong)
    prev = "\n".join(f"- {t['kind']}: {t['reason']} -> descartada: {t['why']}" for t in tried)
    return (
        f"Campo: {c.field}\nPatrón diagnosticado: {c.pattern}\nEvidencia: {c.evidence}\n\n"
        f"Especificación actual:\n<<<\n{description(c.field, specs)}\n>>>\n\n"
        f"Fallos de este campo:\n\n{misses}\n\n"
        f"Variantes ya probadas:\n{prev or '(ninguna)'}\n\n"
        f"Propón {n} variantes de distinto tipo llamando a propose_specs."
    )


async def _call(
    coach: LLMClient, system: str, request: str, tool: str, schema: dict[str, Any]
) -> dict[str, Any] | None:
    response = await coach.complete(
        system=system,
        messages=[UserMessage(request)],
        tools=[ToolSpec(tool, tool, schema, strict=True)],
        max_tokens=16000,
    )
    call = next((c for c in response.tool_calls if c.name == tool), None)
    if response.stop == "max_tokens" or call is None or call.bad_arguments:
        return None
    return dict(call.arguments)


async def diagnose(coach: LLMClient, request: str) -> list[Cluster] | None:
    args = await _call(
        coach,
        (PROMPTS / "coach_diagnose.md").read_text("utf-8"),
        request,
        "diagnose",
        DIAGNOSE_SCHEMA,
    )
    if args is None:
        return None
    return [
        Cluster(
            str(x["field"]),
            str(x["pattern"]),
            str(x["kind"]),
            [str(t) for t in x.get("tenders", [])],
            str(x["evidence"]),
        )
        for x in args.get("clusters", [])
        if isinstance(x, dict) and x.get("field") in FIELDS
    ]


async def propose(coach: LLMClient, request: str, current: str) -> list[Variant]:
    args = await _call(
        coach,
        (PROMPTS / "coach_propose.md").read_text("utf-8"),
        request,
        "propose_specs",
        PROPOSE_SCHEMA,
    )
    out = []
    for x in (args or {}).get("variants", []):
        d = str(x.get("description", "")).strip()
        # a guard, not a judgement: empty, unchanged or a page long is not a field spec
        if d and d != current.strip() and len(d) <= max(3000, 2 * len(current)):
            out.append(Variant(str(x.get("kind", "")), str(x.get("reason", "")), d))
    return out


# --- the run ----------------------------------------------------------------------------------


@dataclass
class SpecRun:
    base_specs: Specs
    final_specs: Specs
    baseline: Measurement
    final: Measurement
    clusters: list[Cluster] = field(default_factory=list)
    steps: list[dict[str, Any]] = field(default_factory=list)
    changed_groups: set[str] = field(default_factory=set)
    placebo_kept: list[str] = field(default_factory=list)  # fields where the control passed
    stopped: str = ""


def _only(tenders: Sequence[FrozenTender], split: str) -> None:
    wrong = [t.number for t in tenders if t.split != split]
    if wrong:
        raise ValueError(f"the coach was given non-{split} tenders: {wrong}")


LEAK_WORDS = 8  # a run of this many words shared with the dev pliegos is a copy


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", fold(text))


def ngrams(texts: Iterable[str], n: int = LEAK_WORDS) -> set[tuple[str, ...]]:
    out: set[tuple[str, ...]] = set()
    for text in texts:
        w = _words(text)
        out.update(tuple(w[i : i + n]) for i in range(len(w) - n + 1))
    return out


def leaks(new: str, old: str, dev: set[tuple[str, ...]], n: int = LEAK_WORDS) -> str | None:
    """A run of `n` words the variant adds (not in the current spec) that appears in the dev
    pliegos, or None. A spec that quotes the pliegos it is measured on fits them, not the task."""
    kept = ngrams([old], n)
    w = _words(new)
    for i in range(len(w) - n + 1):
        g = tuple(w[i : i + n])
        if g in dev and g not in kept:
            return " ".join(g)
    return None


def labelled_groups(tenders: Sequence[FrozenTender]) -> set[str]:
    """The groups with at least one labelled field: the others score nothing and are not run
    (deadline and award criteria have no labels: 2 of 5 calls per tender saved)."""
    labelled = {n for t in tenders for n in t.label.fields}
    return {g.name for g in GROUPS if any(f.name in labelled for f in g.fields)}


async def run_spec_coach(
    coach: LLMClient,
    extraction: LLMClient,
    prompt: str,
    dev: Sequence[FrozenTender],
    rule: CellRule,
    log: Path,
    base_specs: Specs | None = None,
    max_clusters: int = 4,
    variants: int = 3,
    spent: Callable[[], float] = lambda: 0.0,
    max_usd: float = float("inf"),
    mode: Literal["tool", "json"] = "tool",
    style: ReadingStyle = PLAIN,
    max_tokens: int = 8192,
    placebo: bool = True,
) -> SpecRun:
    _only(dev, "dev")
    log.parent.mkdir(parents=True, exist_ok=True)

    def write(entry: dict[str, Any]) -> None:
        with log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")

    specs: Specs = dict(base_specs or {})
    write(
        {
            "event": "start",
            "at": datetime.now(UTC).isoformat(),
            "rule": asdict(rule),
            "dev": [t.number for t in dev],
            "max_clusters": max_clusters,
            "variants": variants,
            "base_specs": specs,
        }
    )

    async def m(s: Specs, repeats: int, only: set[str] | None = None) -> Measurement:
        return await measure(
            extraction,
            prompt,
            dev,
            repeats,
            mode,
            max_tokens,
            style=style,
            groups=apply_specs(s),
            only=only,
        )

    current = await m(specs, rule.baseline_repeats, labelled_groups(dev))
    write(
        {
            "event": "baseline",
            "accuracy": current.accuracy,
            "fields": current.field_accuracy(),
            # every cell's share, so a "fixed" can be checked from the log (E20 could not)
            "cells": {f"{t}/{n}": v for t, fs in current.per_tender.items() for n, v in fs.items()},
        }
    )
    # the dev pliegos and the dev labels' notes: a spec may use neither word for word
    notes = (f.note or "" for d in dev for f in d.label.fields.values())
    dev_grams = ngrams([*(c.text for d in dev for c in d.chunks.values()), *notes])
    run = SpecRun(dict(specs), dict(specs), current, current)
    found = await diagnose(
        coach, diagnose_request(current, specs, rule.baseline_repeats, rule.right_at)
    )
    if found is None:
        run.stopped = "the coach returned no diagnosis"
        write({"event": "end", "stopped": run.stopped})
        return run
    run.clusters = found
    write({"event": "diagnosis", "clusters": [asdict(c) for c in found]})

    todo = [c for c in found if c.kind == "spec"][:max_clusters]
    for c in todo:
        if spent() >= max_usd:
            run.stopped = f"budget: ${spent():.4f} >= ${max_usd}"
            break
        group = group_of(c.field)
        names = [f.name for g in GROUPS if g.name == group for f in g.fields]
        current_spec = description(c.field, specs)
        tried: list[dict[str, Any]] = []
        proposals = await propose(
            coach,
            propose_request(
                c, current, specs, rule.baseline_repeats, rule.right_at, tried, variants
            ),
            current_spec,
        )
        if placebo:  # the A/A control: the current spec as a variant; the rule must never keep it
            proposals.append(Variant("placebo", "control: la especificación actual", current_spec))
        best: tuple[CellVerdict, Measurement, Variant] | None = None
        placebo_kept = False
        for v in proposals:
            if spent() >= max_usd:
                break
            entry: dict[str, Any] = {
                "event": "variant",
                "field": c.field,
                "pattern": c.pattern,
                "kind": v.kind,
                "reason": v.reason,
                "before": current_spec,
                "after": v.description,
            }
            if v.kind != "placebo" and (leak := leaks(v.description, current_spec, dev_grams)):
                # checked by code: the prompt forbids it, and E20's staff variant did it anyway
                why = [f"copies dev pliego text: «{leak}»"]
                entry |= {"kept": False, "stage": 0, "why_not": why, "spent_usd": spent()}
                tried.append({"kind": v.kind, "reason": v.reason, "why": why[0]})
                run.steps.append(entry)
                write(entry)
                continue
            cand = specs | {c.field: v.description}
            first = await m(cand, rule.first, {group})
            if dead := rule.hopeless(current, first, names, c.field):
                entry |= {"kept": False, "stage": 1, "why_not": dead, "spent_usd": spent()}
                tried.append({"kind": v.kind, "reason": v.reason, "why": "; ".join(dead)})
                run.steps.append(entry)
                write(entry)
                continue
            rest = await m(cand, rule.repeats - rule.first, {group})
            full = combine(first, rule.first, rest, rule.repeats - rule.first)
            verdict = rule.judge(current, full, names, c.field)
            stage = 2
            if verdict.keep and rule.confirm:
                stage = 3
                again = await m(cand, rule.confirm, {group})
                if why := rule.confirmed(current, again, names, verdict.fixed):
                    verdict = CellVerdict(False, verdict.fixed, verdict.broken, why)
            entry |= {
                "kept": verdict.keep,
                "stage": stage,
                "fixed": ["/".join(x) for x in verdict.fixed],
                "broken": ["/".join(x) for x in verdict.broken],
                "why_not": verdict.reasons,
                "spent_usd": spent(),
            }
            if v.kind == "placebo":
                placebo_kept = verdict.keep
            elif not verdict.keep:
                tried.append(
                    {"kind": v.kind, "reason": v.reason, "why": "; ".join(verdict.reasons)}
                )
            elif best is None or len(verdict.fixed) > len(best[0].fixed):
                best = (verdict, full, v)
            run.steps.append(entry)
            write(entry)
        if placebo_kept:
            # noise passed the rule in this pattern: nothing in it can be told from noise
            run.placebo_kept.append(c.field)
            write({"event": "placebo_kept", "field": c.field, "adopted": None})
            best = None
        if best is not None:
            verdict, full, v = best
            specs = specs | {c.field: v.description}
            current = merge(current, full, names)
            run.changed_groups.add(group)
            write(
                {
                    "event": "kept",
                    "field": c.field,
                    "kind": v.kind,
                    "fixed": ["/".join(x) for x in verdict.fixed],
                }
            )
    run.final_specs, run.final = specs, current
    write(
        {
            "event": "end",
            "accuracy": current.accuracy,
            "kept": [s["field"] for s in run.steps if s.get("kept") and s["kind"] != "placebo"],
            "placebo_kept": run.placebo_kept,
            "stopped": run.stopped,
            "final_specs": specs,
            "for_a_person": [asdict(c) for c in found if c.kind in FOR_A_PERSON],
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
    groups: list[str]


async def heldout_gain(
    extraction: LLMClient,
    prompt: str,
    base_specs: Specs,
    final_specs: Specs,
    heldout: Sequence[FrozenTender],
    groups: set[str],
    repeats: int,
    seed: int = 7,
    resamples: int = 2000,
    mode: Literal["tool", "json"] = "tool",
    style: ReadingStyle = PLAIN,
    max_tokens: int = 8192,
) -> HeldoutGain:
    """Base vs final specs on the half the coach never saw, once, over the groups it changed
    (the others extract the same by construction), with a bootstrap interval."""
    _only(heldout, "heldout")

    async def m(s: Specs) -> Measurement:
        return await measure(
            extraction,
            prompt,
            heldout,
            repeats,
            mode,
            max_tokens,
            style=style,
            groups=apply_specs(s),
            only=groups,
        )

    b, f = await m(base_specs), await m(final_specs)
    bt, ft = b.tender_accuracy(), f.tender_accuracy()
    diffs = [ft[t] - bt[t] for t in bt if t in ft]
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choice(diffs) for _ in diffs) for _ in range(resamples))
    return HeldoutGain(
        b.accuracy,
        f.accuracy,
        statistics.fmean(diffs),
        means[int(0.025 * resamples)],
        means[int(0.975 * resamples) - 1],
        len(diffs),
        sorted(groups),
    )
