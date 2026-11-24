"""Score saved analyses (runs/analyses/) against labels (data/labels/). No model calls.

Per tender:
- each labelled field: is the value right (rules per field, below) and is the citation on the
  labelled page;
- retrieval: was a chunk holding the labelled quote among the chunks the field's group query
  returned (recall@k). Chunks are matched by the quote, not by id, so labels outlive chunking;
- the decision: right or wrong, and who made it (rules, requirements, model, none).

Across tenders, besides accuracies:
- precision of the no-gos made by code (rules and requirements): automatic and not subject to the
  threshold, so they are measured on their own;
- the company's outcome (24 Nov, nobody reviews by hand): discarded, candidate or needs_info
  (`licita.decide.decision.client_status`). For each threshold (the confidence a model no-go
  needs to discard): the labelled gos discarded (the gate: any one fails the system), the
  accuracy of the outcome (a go labelled go is right as a candidate, a no-go as discarded;
  needs_info is pending, neither), and the candidates that were no-gos (the noise the company
  still reads: without this counter-measure, discarding nothing would pass the gate). The
  threshold to use is the lowest that discards no labelled go.

Value rules: amounts within 0.5% (or 1 €); solvency as requirements matched one to one, each with
its alternatives matched one to one by kind and amount (or multiple and base; either, when the
label has both); certifications as sets of normalised keys (the 4-5 digit number, ENS with its
category, else the name without brackets); classification required or not; free text
(object, staff) is scored on presence only: whether the model found it where the label says.

Every wrong field gets a cause (audit, 22 Nov), because each cause has a different fix:
- retrieval: the labelled quote was in no chunk the field's group was shown: no prompt fixes it;
- reading: the quote was shown and the model got the value wrong (or said not found);
- invented: the pliego does not ask for it (label "absent" or waived) and the model reported one;
- unlocatable: the labelled quote is in no chunk at all (chunking, PDF text or the label's quote).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from licita.decide.decision import Status, client_status
from licita.documents.chunk import Chunk
from licita.evals.labels import FieldLabel, Label, Where
from licita.extract.citations import quote_in
from licita.extract.fields import GROUPS
from licita.extract.solvency import classification_status, requirements_of
from licita.retrieval.text import fold

GROUP_OF = {f.name: g.name for g in GROUPS for f in g.fields}
AMOUNTS = {"budget_eur", "estimated_value_eur", "max_duration_months", "duration_months"}
PRESENCE_ONLY = {"contract_object", "required_staff"}


@dataclass(frozen=True)
class FieldScore:
    name: str
    correct: bool
    located: bool | None  # citation on the labelled page; None when there is nothing to locate
    retrieved: bool | None  # labelled quote among the group's hits; None if absent/unlocatable
    gold: Any
    predicted: Any
    model_check: str
    cause: str | None = None  # why it is wrong (module docstring); None when right


@dataclass(frozen=True)
class TenderScore:
    number: str
    split: str
    gold_decision: str
    decision: str | None
    route: str
    decided_by: str
    confidence: float | None
    cited: bool
    fields: list[FieldScore]
    unlocatable: list[str] = field(default_factory=list)  # labelled quotes found in no chunk
    needs_info: bool = False
    proven: bool = False  # a no-go on a proven excluding requirement (E19)

    @property
    def decision_correct(self) -> bool:
        return self.decision == self.gold_decision

    def status(self, threshold: float) -> Status:
        return client_status(
            self.decision,
            self.decided_by,
            self.confidence,
            self.cited,
            self.needs_info,
            threshold,
            self.proven,
        )

    def outcome_correct(self, threshold: float) -> bool | None:
        """Right for the company: a go kept as a candidate, a no-go discarded; None if pending."""
        st = self.status(threshold)
        if st == "needs_info":
            return None
        return st == ("candidate" if self.gold_decision == "go" else "discarded")


def _close(a: Any, b: Any) -> bool:
    try:
        x, y = float(a), float(b)
    except (TypeError, ValueError):
        return False
    return abs(x - y) <= max(1.0, 0.005 * max(abs(x), abs(y)))


def _same_criterion(g: Mapping[str, Any], p: Mapping[str, Any]) -> bool:
    """Same kind and amount. A label may hold both the figure and the formula when the pliego
    gives both in different places (the insurance of 20957105: "igual o superior al valor
    estimado" here, 600.000 EUR in another section): either one is right."""
    if g.get("kind") != p.get("kind"):
        return False
    has_amount, has_formula = g.get("amount_eur") is not None, g.get("multiple") is not None
    if has_amount and _close(g["amount_eur"], p.get("amount_eur")):
        return True
    if has_formula and _close(g["multiple"], p.get("multiple")) and g.get("base") == p.get("base"):
        return True
    if has_amount or has_formula:
        return False
    return p.get("amount_eur") is None and p.get("multiple") is None


def _same_alternatives(g: Sequence[Mapping[str, Any]], p: Sequence[Mapping[str, Any]]) -> bool:
    if len(g) != len(p):
        return False
    left = list(p)
    for gc in g:
        match = next((pc for pc in left if _same_criterion(gc, pc)), None)
        if match is None:
            return False
        left.remove(match)
    return True


def _same_solvency(gold: Any, pred: Any) -> bool:
    """Same requirements, each with the same alternatives, in any order."""
    g, left = requirements_of(gold), requirements_of(pred)
    if len(g) != len(left):
        return False
    for req in g:
        match = next((r for r in left if _same_alternatives(req, r)), None)
        if match is None:
            return False
        left.remove(match)
    return True


def _cert_keys(certs: Any) -> set[str]:
    keys = set()
    for c in certs or []:
        text = fold(str(c))
        if "esquema nacional de seguridad" in text or re.search(r"\bens\b", text):
            level = re.search(r"\b(basic|medi|alt)", text)
            keys.add(f"ens:{level.group(1) if level else '?'}")
        elif numbers := re.findall(r"\d{4,5}", text):
            keys.add(numbers[0])
        else:  # the name without what the model adds in brackets ("FIWARE-Ready (otorgada ...)")
            # nor a leading "certificado de" ("Certificado de partner de IBM" = "Partner de IBM")
            name = re.sub(r"\s*\([^)]*\)", "", text)
            name = re.sub(r"^(certificad[oa]|certificacion|acreditacion)\s+(de|del)\s+", "", name)
            keys.add(name.strip())
    return keys


def _empty(v: Any) -> bool:
    if isinstance(v, Mapping):
        return not requirements_of(v)
    return v in (None, [], "")


def value_correct(name: str, gold: FieldLabel, pred_value: Any, pred_check: str) -> bool:
    if name == "classification":  # what the decision acts on: required or not
        gold_required = not gold.absent and classification_status(gold.value) == "required"
        pred_required = pred_check == "verified" and classification_status(pred_value) == "required"
        return gold_required == pred_required
    if gold.absent:  # not required: right unless the model reports a cited requirement
        return not (pred_check == "verified" and not _empty(pred_value))
    if pred_check not in ("verified", "explicit_none"):
        return False
    if name in AMOUNTS:
        return _close(gold.value, pred_value)
    if name in ("economic_solvency", "technical_solvency"):
        return _same_solvency(gold.value, pred_value)
    if name == "certifications":
        return _cert_keys(gold.value) == _cert_keys(pred_value)
    return pred_value not in (None, [], "")  # presence only


def _where(c: Mapping[str, Any] | None) -> tuple[str, int] | None:
    return None if not c else (c["chunk"].split(":", 1)[0], int(c["page"]))


def score_tender(
    label: Label, analysis: Mapping[str, Any], chunks: Mapping[str, Chunk]
) -> TenderScore:
    """`chunks`: every chunk of the tender's pliegos, by id, as the analysis made them."""
    hits = {g: {h["chunk"] for h in hs} for g, hs in analysis.get("hits", {}).items()}
    # stopped before extraction (a feed rule, no documents): its fields say nothing about
    # retrieval or reading, and they are left out of the field accuracies
    extracted = bool(analysis.get("fields"))
    fields, unlocatable = [], []
    for name, gold in label.fields.items():
        pred = analysis.get("fields", {}).get(name, {"value": None, "check": "missing"})
        located = retrieved = None
        if isinstance(gold.where, Where) and not gold.where.waived:
            w = gold.where
            located = _where(pred.get("citation")) == (w.doc, w.page)
            holding = {
                cid
                for cid, c in chunks.items()
                if c.doc == w.doc and w.page in c.pages and quote_in(w.quote, c.text)
            }
            if holding:
                retrieved = bool(holding & hits.get(GROUP_OF.get(name, ""), set()))
            else:
                unlocatable.append(name)
        correct = value_correct(name, gold, pred.get("value"), pred.get("check", "missing"))
        fields.append(
            FieldScore(
                name,
                correct,
                located,
                retrieved,
                gold.value,
                pred.get("value"),
                pred.get("check", "missing"),
                None if correct else miss_cause(gold, retrieved) if extracted else NOT_EXTRACTED,
            )
        )
    o = analysis["outcome"]
    assert label.decision is not None
    return TenderScore(
        label.number,
        label.split,
        label.decision,
        o["decision"],
        o["route"],
        o["by"],
        o.get("confidence"),
        o.get("citation") is not None,
        fields,
        unlocatable,
        bool(o.get("needs_info")),
        bool(o.get("proven")),
    )


NOT_EXTRACTED = "not_extracted"


def miss_cause(gold: FieldLabel, retrieved: bool | None) -> str:
    """Why a wrong field is wrong: retrieval, reading, invented or unlocatable."""
    if gold.absent:
        return "invented"
    if retrieved is None:
        return "unlocatable"
    return "reading" if retrieved else "retrieval"


def wilson_lower(successes: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = successes / n
    centre = p + z * z / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centre - spread) / (1 + z * z / n)


@dataclass(frozen=True)
class ThresholdPoint:
    """The company's outcomes over the labelled tenders if no-gos discard at `threshold`."""

    threshold: float
    n: int
    lost_go: int  # labelled go, discarded: the gate
    discarded: int
    false_candidates: int  # labelled no-go, shown as a candidate: noise the company reads
    candidates: int
    pending: int  # needs_info: a question to the company
    correct: int

    @property
    def accuracy(self) -> float | None:
        return self.correct / self.n if self.n else None

    @property
    def passes_gate(self) -> bool:
        return self.lost_go == 0


def threshold_curve(
    scores: Sequence[TenderScore], thresholds: Iterable[float] | None = None
) -> list[ThresholdPoint]:
    model = [s.confidence for s in scores if s.decided_by == "model" and s.confidence is not None]
    grid = sorted(set(thresholds or [0.5, 0.6, 0.7, 0.8, 0.9, 0.95]) | set(model))
    points = []
    for t in grid:
        st = [(s, s.status(t)) for s in scores]
        points.append(
            ThresholdPoint(
                t,
                len(scores),
                sum(1 for s, x in st if x == "discarded" and s.gold_decision == "go"),
                sum(1 for _, x in st if x == "discarded"),
                sum(1 for s, x in st if x == "candidate" and s.gold_decision != "go"),
                sum(1 for _, x in st if x == "candidate"),
                sum(1 for _, x in st if x == "needs_info"),
                sum(1 for s in scores if s.outcome_correct(t)),
            )
        )
    return points


def pick_threshold(curve: Sequence[ThresholdPoint]) -> float | None:
    """The lowest threshold that discards no labelled go: it discards the most no-gos the gate
    allows. Lower thresholds can only discard more, so the gate holds from here up."""
    ok = [p.threshold for p in curve if p.passes_gate]
    return min(ok, default=None)


@dataclass
class Report:
    scores: list[TenderScore]
    curve: list[ThresholdPoint]
    threshold: float | None

    def field_table(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for name in dict.fromkeys(f.name for s in self.scores for f in s.fields):
            fs = [
                f
                for s in self.scores
                for f in s.fields
                if f.name == name and f.cause != NOT_EXTRACTED
            ]
            if not fs:
                continue
            loc = [f.located for f in fs if f.located is not None]
            ret = [f.retrieved for f in fs if f.retrieved is not None]
            out[name] = {
                "n": len(fs),
                "value": sum(f.correct for f in fs) / len(fs),
                "located": sum(loc) / len(loc) if loc else None,
                "retrieved": sum(ret) / len(ret) if ret else None,
                "retrieved_n": len(ret),
            }
        return out

    def causes(self) -> dict[str, dict[str, int]]:
        """Field -> cause -> number of wrong values, plus a TOTAL row."""
        out: dict[str, dict[str, int]] = {}
        for s in self.scores:
            for f in s.fields:
                if f.cause:
                    for key in (f.name, "TOTAL"):
                        row = out.setdefault(key, {})
                        row[f.cause] = row.get(f.cause, 0) + 1
        return out

    def summary(self) -> dict[str, Any]:
        n = len(self.scores)
        code = [s for s in self.scores if s.decided_by in ("rules", "requirements") and s.decision]
        code_ok = sum(s.decision_correct for s in code)
        chosen = next((p for p in self.curve if p.threshold == self.threshold), None)
        gos = sum(1 for s in self.scores if s.gold_decision == "go")
        return {
            "tenders": n,
            "labelled_go": gos,
            "decision_accuracy": sum(s.decision_correct for s in self.scores) / n if n else None,
            "code_decisions": len(code),
            "code_precision": code_ok / len(code) if code else None,
            "code_precision_wilson_low": wilson_lower(code_ok, len(code)) if code else None,
            "threshold": self.threshold,
            "gate_passed": chosen.passes_gate if chosen else False,
            "outcome_accuracy": chosen.accuracy if chosen else None,
            "outcome_accuracy_wilson_low": wilson_lower(chosen.correct, n) if chosen else None,
            "lost_go": chosen.lost_go if chosen else None,
            "false_candidates": chosen.false_candidates if chosen else None,
            "pending": chosen.pending if chosen else None,
            "unlocatable_quotes": sum(len(s.unlocatable) for s in self.scores),
        }


def report(scores: list[TenderScore]) -> Report:
    curve = threshold_curve(scores)
    return Report(scores, curve, pick_threshold(curve))
