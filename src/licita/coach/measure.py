"""Measuring an extraction prompt: re-extract over frozen inputs, score against the labels.

Everything but the prompt is frozen, so a change in the score is the prompt's doing:
- the chunks each field group was shown are the ones the saved analysis retrieved
  (`runs/analyses/<n>.json`, "hits"), rebuilt from the pliegos by the same deterministic
  chunking; retrieval is not re-run;
- the field schema and the model are fixed by config;
- scoring uses the same rule as `licita eval` (licita.evals.score.value_correct).

A measurement runs every tender `repeats` times: the same prompt on the same input does not give
the same answer twice, and a gain smaller than that noise is no gain.
"""

from __future__ import annotations

import asyncio
import statistics
from collections.abc import Coroutine, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from licita.documents.chunk import Chunk
from licita.evals.labels import Label
from licita.evals.score import value_correct
from licita.extract.citations import FieldResult, check_field
from licita.extract.extractor import extract_group
from licita.extract.fields import GROUPS, FieldGroup
from licita.llm.base import LLMClient
from licita.retrieval.hybrid import Hit


@dataclass(frozen=True)
class FrozenTender:
    """One labelled tender with the inputs its extraction saw."""

    label: Label
    hits: dict[str, list[Hit]]  # field group -> the chunks retrieved for it
    chunks: dict[str, Chunk]

    @property
    def number(self) -> str:
        return self.label.number

    @property
    def split(self) -> str:
        return self.label.split


def freeze(
    label: Label, analysis: Mapping[str, Any], chunks: Mapping[str, Chunk]
) -> FrozenTender | None:
    """The tender's frozen inputs, or None when the saved analysis has no retrieval to replay
    (stopped by a feed rule, no documents) or its chunk ids no longer exist (chunking changed)."""
    saved = analysis.get("hits") or {}
    if not saved:
        return None
    hits: dict[str, list[Hit]] = {}
    for group, hs in saved.items():
        rebuilt = []
        for h in hs:
            c = chunks.get(h["chunk"])
            if c is None:
                return None
            rebuilt.append(Hit(c, 0.0, h.get("bm25"), h.get("dense", 0)))
        hits[group] = rebuilt
    return FrozenTender(label, hits, dict(chunks))


async def extract_fields(
    llm: LLMClient,
    prompt: str,
    tender: FrozenTender,
    mode: Literal["tool", "json"] = "tool",
    max_tokens: int = 4096,
    cache: bool = False,
) -> dict[str, FieldResult]:
    """The extraction node, minus retrieval: one call per field group, citations checked.

    With `cache` (every group sees the same chunks), the first group runs alone so it writes the
    cache before the others read it; launched together, all of them would write it."""
    groups = [g for g in GROUPS if g.name in tender.hits]

    def one(g: FieldGroup) -> Coroutine[Any, Any, dict[str, Any] | None]:
        return extract_group(llm, prompt, g, tender.hits[g.name], mode, max_tokens, cache)

    if cache and groups:
        raws = [await one(groups[0]), *await asyncio.gather(*(one(g) for g in groups[1:]))]
    else:
        raws = list(await asyncio.gather(*(one(g) for g in groups)))
    out: dict[str, FieldResult] = {}
    for g, raw in zip(groups, raws, strict=True):
        for f in g.fields:
            out[f.name] = (
                FieldResult(f.name, None, "truncated", None)
                if raw is None
                else check_field(f.name, raw.get(f.name), tender.chunks)
            )
    return out


def score_fields(tender: FrozenTender, fields: Mapping[str, FieldResult]) -> dict[str, bool]:
    """Labelled field -> right or wrong, by the rule `licita eval` uses."""
    result = {}
    for name, gold in tender.label.fields.items():
        f = fields.get(name)
        result[name] = value_correct(
            name, gold, f.value if f else None, f.check if f else "missing"
        )
    return result


@dataclass(frozen=True)
class Miss:
    """A field the prompt got wrong, as the coach is allowed to see it (dev only)."""

    tender: str
    field: str
    gold: Any
    predicted: Any
    check: str
    gold_quote: str | None


@dataclass
class Measurement:
    """Per tender, per field: the share of repeats that got it right (0..1)."""

    per_tender: dict[str, dict[str, float]]
    repeat_accuracy: list[float]  # overall accuracy of each repeat: the noise
    misses: list[Miss] = field(default_factory=list)  # from the last repeat

    @property
    def accuracy(self) -> float:
        cells = [v for fields in self.per_tender.values() for v in fields.values()]
        return sum(cells) / len(cells) if cells else 0.0

    def tender_accuracy(self) -> dict[str, float]:
        return {t: sum(f.values()) / len(f) for t, f in self.per_tender.items() if f}

    def field_accuracy(self) -> dict[str, float]:
        names = sorted({n for f in self.per_tender.values() for n in f})
        return {
            n: statistics.fmean(f[n] for f in self.per_tender.values() if n in f) for n in names
        }

    @property
    def noise(self) -> float:
        """Standard deviation of the overall accuracy across repeats."""
        return statistics.stdev(self.repeat_accuracy) if len(self.repeat_accuracy) > 1 else 0.0


async def measure(
    llm: LLMClient,
    prompt: str,
    tenders: Sequence[FrozenTender],
    repeats: int = 3,
    mode: Literal["tool", "json"] = "tool",
    max_tokens: int = 4096,
    cache: bool = False,
) -> Measurement:
    right: dict[str, dict[str, int]] = {t.number: {} for t in tenders}
    repeat_accuracy: list[float] = []
    misses: list[Miss] = []
    for r in range(repeats):
        scored = await asyncio.gather(
            *(extract_fields(llm, prompt, t, mode, max_tokens, cache) for t in tenders)
        )
        cells = 0
        hits = 0
        for t, fields in zip(tenders, scored, strict=True):
            for name, ok in score_fields(t, fields).items():
                right[t.number][name] = right[t.number].get(name, 0) + int(ok)
                cells += 1
                hits += int(ok)
                if not ok and r == repeats - 1:
                    gold = t.label.fields[name]
                    f = fields.get(name)
                    misses.append(
                        Miss(
                            t.number,
                            name,
                            gold.value,
                            f.value if f else None,
                            f.check if f else "missing",
                            getattr(gold.where, "quote", None),
                        )
                    )
        repeat_accuracy.append(hits / cells if cells else 0.0)
    per_tender = {t: {n: k / repeats for n, k in f.items()} for t, f in right.items()}
    return Measurement(per_tender, repeat_accuracy, misses)


def load_frozen(
    cfg: Any, labels: Sequence[Label], analyses: Path = Path("runs/analyses")
) -> tuple[list[FrozenTender], list[str]]:
    """Frozen inputs for the labels that have a replayable analysis; the rest by number."""
    import json

    from licita.evals.run import _chunks

    frozen, skipped = [], []
    for lb in labels:
        path = analyses / f"{lb.number}.json"
        if not path.exists():
            skipped.append(lb.number)
            continue
        analysis = json.loads(path.read_text("utf-8"))
        ft = freeze(lb, analysis, _chunks(cfg, lb.entry_id))
        if ft is None:
            skipped.append(lb.number)
        else:
            frozen.append(ft)
    return frozen, skipped
