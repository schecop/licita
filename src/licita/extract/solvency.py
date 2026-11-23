"""Reading solvency and classification values, in every shape they have had.

Solvency is a list of requirements, all of them mandatory, each with the alternatives the bidder
may choose from (23 Nov): "(turnover or a bank report) and an insurance" is two requirements, the
first with two alternatives. The flat shape before it ({any_of, criteria}) could not say that: a
pliego that lets the bidder choose its economic means but makes an insurance mandatory came out
either all-of or any-of, both wrong (20957105). Old analyses and labels keep the flat shape, so
both are read here: any_of true is one requirement with every criterion as an alternative; any_of
false is one requirement per criterion.

Classification is {status, value} since 23 Nov: required, alternative (accepted instead of
solvency, the usual case for services) or not_required. Before, it was a bare string, which read
as required even when the pliego only offered it as a substitute (20906490, 20967453).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

Criterion = Mapping[str, Any]
ClassificationStatus = Literal["required", "alternative", "not_required"]


def _key(c: Criterion) -> tuple[Any, ...]:
    return (c.get("kind"), c.get("amount_eur"), c.get("multiple"), c.get("base"))


def _unique(criteria: list[Criterion]) -> list[Criterion]:
    seen: set[tuple[Any, ...]] = set()
    out = []
    for c in criteria:
        if (k := _key(c)) not in seen:
            seen.add(k)
            out.append(c)
    return out


def requirements_of(value: Any) -> list[list[Criterion]]:
    """All-of list of any-of lists of criteria; [] when there is nothing to read.

    Repeats are dropped (an alternative twice in one requirement, a requirement twice): the
    nested shape made the model list one means once per bullet or per document (23 Nov,
    20957685), and a repeat says nothing new to the decision or the score."""
    if not isinstance(value, Mapping):
        return []
    if "requirements" in value:
        out: list[list[Criterion]] = []
        seen: set[frozenset[tuple[Any, ...]]] = set()
        for r in value.get("requirements") or []:
            alts = r.get("alternatives") if isinstance(r, Mapping) else None
            crit = _unique([c for c in alts or [] if isinstance(c, Mapping)])
            if crit and (k := frozenset(_key(c) for c in crit)) not in seen:
                seen.add(k)
                out.append(crit)
        return out
    criteria = [c for c in value.get("criteria") or [] if isinstance(c, Mapping)]
    if not criteria:
        return []
    return [criteria] if value.get("any_of") else [[c] for c in criteria]


def classification_status(value: Any) -> ClassificationStatus | None:
    """None when nothing was said; a bare string (the old shape) is a required one."""
    if isinstance(value, Mapping):
        status = value.get("status")
        if status in ("required", "alternative", "not_required"):
            return status  # type: ignore[no-any-return]
        return None
    if isinstance(value, str) and value.strip():
        return "required"
    return None


def classification_text(value: Any) -> str | None:
    if isinstance(value, Mapping):
        v = value.get("value")
        return str(v) if v else None
    return value if isinstance(value, str) and value.strip() else None
