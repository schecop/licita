"""The company profile (fictional) that tenders are matched against.

Two layers (24 Nov, Pablo: "la información de la empresa ha de estar viva, en lectura y
escritura"): `profile.yaml` is only the onboarding seed; what the company answers or corrects
later lives as facts in the knowledge store (ADR-0004), and `live_profile` lays the current
facts over the seed. The rules and the decision model read the live profile, so an answer or a
correction changes the next decision without touching the YAML.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import TYPE_CHECKING, Any

import yaml
from pydantic import BaseModel, ConfigDict

if TYPE_CHECKING:
    from licita.knowledge import Fact

SOLVENCY_KEY = "finance.solvency"
AMOUNTS = ("annual_turnover_eur", "net_worth_eur", "professional_liability_insurance_eur")
PROJECTS_KEY = "track_record.projects"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Range(_Strict):
    min: Decimal
    max: Decimal


class Solvency(_Strict):
    annual_turnover_eur: Decimal
    staff: int
    similar_contracts_last_3y_eur: Decimal
    # other ways pliegos ask for economic solvency (ADR-0003)
    professional_liability_insurance_eur: Decimal | None = None
    net_worth_eur: Decimal | None = None
    certifications: list[str]
    ens_level: str | None
    classification: str | None
    # from the company's projects (track_record.projects), when known: every project summed by
    # year. Whether a project counts as "similar" is the pliego's definition, not code's.
    similar_by_year_eur: dict[int, Decimal] | None = None
    projects_complete: bool = False


class CompanyProfile(_Strict):
    name: str
    city: str
    summary: str
    cpv_prefixes: list[str]
    budget_eur: Range
    regions: list[str]
    solvency: Solvency
    languages: list[str]
    # onboarding seed of the company knowledge (ADR-0004): fact key -> value, loaded once
    knowledge: dict[str, dict[str, Any]] = {}


def load_profile(path: Path = Path("data/company/profile.yaml")) -> CompanyProfile:
    return CompanyProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def _num(v: Any) -> int | float | None:
    if v is None:
        return None
    d = Decimal(str(v))
    return int(d) if d == d.to_integral_value() else float(d)


def solvency_seed(p: CompanyProfile) -> dict[str, Any]:
    """The `finance.solvency` fact the onboarding stores from the YAML (JSON-ready)."""
    s = p.solvency
    return {
        "annual_turnover_eur": _num(s.annual_turnover_eur),
        "net_worth_eur": _num(s.net_worth_eur),
        "professional_liability_insurance_eur": _num(s.professional_liability_insurance_eur),
        "staff": s.staff,
        "certifications": list(s.certifications),
        "ens_level": s.ens_level,
        "classification": s.classification,
    }


def _dec(v: Any) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return Decimal(str(v))
    except InvalidOperation:
        return None


def live_profile(p: CompanyProfile, facts: Sequence[Fact]) -> CompanyProfile:
    """The seed with the company's current facts laid over it (a fact always wins)."""
    current = {f.key: f for f in facts if f.superseded_by is None}
    update: dict[str, Any] = {}
    if (f := current.get(SOLVENCY_KEY)) is not None:
        v = f.value
        for name in AMOUNTS:
            if name in v:
                update[name] = _dec(v[name])
        if isinstance(v.get("staff"), int):
            update["staff"] = v["staff"]
        for name in ("certifications", "ens_level", "classification"):
            if name in v:
                update[name] = v[name]
        if update.get("annual_turnover_eur") is None:  # required by the seed's shape
            update.pop("annual_turnover_eur", None)
    if (f := current.get(PROJECTS_KEY)) is not None:
        by_year: dict[int, Decimal] = defaultdict(Decimal)
        for project in f.value.get("projects") or []:
            year, amount = project.get("year"), _dec(project.get("annual_eur"))
            if isinstance(year, int) and amount is not None:
                by_year[year] += amount
        if by_year:
            update["similar_by_year_eur"] = dict(by_year)
            update["projects_complete"] = f.status == "complete"
    if not update:
        return p
    return p.model_copy(update={"solvency": p.solvency.model_copy(update=update)})
