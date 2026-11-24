"""The live profile (24 Nov): what the company answered or corrected wins over the YAML seed,
and the rules read it. Before this, the rules read only `profile.yaml`, so technical solvency
stayed "open" in 18 of 19 tenders although the company had already listed its projects."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from licita.decide.requirements import check_requirements
from licita.documents.chunk import Chunk
from licita.extract.citations import check_field
from licita.knowledge import Fact, FactStatus
from licita.profile import (
    PROJECTS_KEY,
    SOLVENCY_KEY,
    live_profile,
    load_profile,
    solvency_seed,
)

SEED = load_profile(Path("data/company/profile.yaml"))
CID = "PCAP:p6:0"
CHUNKS = {CID: Chunk(CID, "PCAP", 6, "servicios de igual o similar naturaleza")}

# the projects the simulated company gave on 22 Nov: 2025 520k, 2024 260k, 2023 120k
PROJECTS = [
    {"type": "Plataforma de datos en AWS", "client": "public", "annual_eur": 240000, "year": 2025},
    {"type": "Proyecto data driven", "client": "public", "annual_eur": 100000, "year": 2025},
    {"type": "Mantenimiento Java", "client": "public", "annual_eur": 180000, "year": 2025},
    {"type": "Cuadros de mando BI", "client": "public", "annual_eur": 110000, "year": 2024},
    {"type": "Aplicación Python", "client": "private", "annual_eur": 150000, "year": 2024},
    {"type": "Plataforma Azure", "client": "private", "annual_eur": 120000, "year": 2023},
]


def _fact(key: str, value: dict[str, Any], status: FactStatus = "complete", id: int = 1) -> Fact:
    return Fact(
        id=id,
        company_id="c",
        key=key,
        schema_version=1,
        value=value,
        status=status,
        source="question",
        origin_tender=None,
        answered_by=None,
        answered_at=datetime(2026, 11, 22, tzinfo=UTC),
        valid_until=None,
        superseded_by=None,
    )


def _technical(amount: float, *facts: Fact) -> tuple[str, str]:
    crit = {"kind": "similar_services", "amount_eur": amount, "multiple": None, "base": None}
    raw = {
        "value": {"requirements": [{"alternatives": [crit]}]},
        "chunk_id": CID,
        "quote": "servicios de igual o similar naturaleza",
    }
    fields = {"technical_solvency": check_field("technical_solvency", raw, CHUNKS)}
    [req] = check_requirements(fields, live_profile(SEED, facts))
    return req.verdict, req.reason


def test_no_facts_is_the_seed() -> None:
    assert live_profile(SEED, []) == SEED


def test_a_corrected_figure_wins_over_the_yaml() -> None:
    value = solvency_seed(SEED) | {"annual_turnover_eur": 2_000_000, "ens_level": "alto"}
    s = live_profile(SEED, [_fact(SOLVENCY_KEY, value)]).solvency
    assert s.annual_turnover_eur == Decimal(2_000_000)
    assert s.ens_level == "alto"
    assert s.net_worth_eur == SEED.solvency.net_worth_eur  # untouched figures stay


def test_projects_are_summed_by_year() -> None:
    s = live_profile(SEED, [_fact(PROJECTS_KEY, {"projects": PROJECTS})]).solvency
    by_year = {2025: Decimal(520000), 2024: Decimal(260000), 2023: Decimal(120000)}
    assert s.similar_by_year_eur == by_year
    assert s.projects_complete


def test_without_projects_an_annual_amount_stays_open() -> None:
    verdict, reason = _technical(23275)
    assert verdict == "open" and "one year?" in reason


def test_the_best_year_meets_the_amount_but_similarity_is_left_to_judge() -> None:
    """GOC (20957910) asks 23.275 € in the best year; the company did 520k in 2025. Code says
    the amount is met under either reading, never "pass": whether a Java maintenance counts as
    "similar" to the UJI framework is the pliego's definition and the model's call."""
    verdict, reason = _technical(23275, _fact(PROJECTS_KEY, {"projects": PROJECTS}))
    assert verdict == "open"
    assert "amount met" in reason and "2025 €520,000" in reason


def test_short_in_the_best_year_but_not_in_the_total_is_open() -> None:
    verdict, reason = _technical(600_000, _fact(PROJECTS_KEY, {"projects": PROJECTS}))
    assert verdict == "open" and "best year or the total" in reason


def test_short_even_in_the_total_fails_only_with_a_complete_list() -> None:
    projects = {"projects": PROJECTS}
    assert _technical(1_000_000, _fact(PROJECTS_KEY, projects))[0] == "fail"
    # an incomplete list may be missing projects: never a code no-go on it
    assert _technical(1_000_000, _fact(PROJECTS_KEY, projects, "incomplete"))[0] == "open"
