"""What the company does with its tenders (licita.tracking): stages, the trash and its retention,
and why it discards one, turned into profile suggestions only the company can accept."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from licita.answers import load_taxonomy
from licita.knowledge import KnowledgeStore
from licita.tracking import TenderInfo, TrackingStore, suggest

CO = "acme"
TAXONOMY = Path("data/company/taxonomy.yaml")


@pytest.fixture
def db(tmp_path: Path) -> Path:
    return tmp_path / "licita.db"


@pytest.fixture
def tr(db: Path) -> TrackingStore:
    return TrackingStore(db, CO, retention_days=30)


@pytest.fixture
def ks(db: Path) -> KnowledgeStore:
    k = KnowledgeStore(db)
    load_taxonomy(k, TAXONOMY)
    return k


def test_an_untouched_tender_is_new_and_every_change_is_in_its_history(tr: TrackingStore) -> None:
    assert tr.state("1").stage == "nueva"
    tr.set_stage("1", "interesa")
    tr.set_stage("1", "preparando")
    tr.set_notes("1", "pedir certificado a Hacienda")
    s = tr.state("1")
    assert (s.stage, s.notes) == ("preparando", "pedir certificado a Hacienda")
    assert [h["kind"] for h in tr.history("1")] == ["stage", "stage", "notes"]
    assert tr.history("1")[1]["from"] == "interesa"
    with pytest.raises(ValueError):
        tr.set_stage("1", "quizá")


def test_the_trash_restores_and_keeps_the_stage(tr: TrackingStore) -> None:
    tr.set_stage("1", "interesa")
    assert tr.trash("1").trashed
    assert tr.restore("1").trashed is False
    assert tr.state("1").stage == "interesa"


def test_past_the_retention_a_trashed_tender_is_purged_not_deleted(tr: TrackingStore) -> None:
    tr.trash("1")
    old = (datetime.now(UTC) - timedelta(days=31)).isoformat()
    tr.db.execute("update tender_state set trashed_at = ? where number = '1'", (old,))
    tr.db.commit()
    assert tr.purged() == {"1"}
    assert "purge" in [h["kind"] for h in tr.history("1")]


def test_discarding_as_not_our_activity_proposes_a_service_not_offered(
    tr: TrackingStore, ks: KnowledgeStore
) -> None:
    ks.add_fact(
        CO, "services.lines", {"offered": ["datos"]}, status="incomplete", source="onboarding"
    )
    facts = {f.key: f for f in ks.facts(CO)}
    s = tr.feedback(
        "1", "actividad", "", TenderInfo("SOC 24x7", contract_object="un SOC 24x7"), facts
    )
    assert s is not None and s.key == "services.lines" and s.status == "pending"
    assert s.value == {"offered": ["datos"], "not_offered": ["un SOC 24x7"]}
    assert tr.history("1")[-1]["reason"] == "actividad"
    # nothing changes until the company accepts
    assert ks.fact(CO, "services.lines").value == {"offered": ["datos"]}  # type: ignore[union-attr]


def test_accepting_a_suggestion_makes_it_a_fact_and_dismissing_changes_nothing(
    tr: TrackingStore, ks: KnowledgeStore
) -> None:
    s = tr.feedback("1", "actividad", "", TenderInfo("SOC", contract_object="SOC"), {})
    assert s is not None
    done = tr.resolve(
        s.id, True, ks, value={"offered": ["datos"], "not_offered": ["SOC gestionado"]}
    )
    f = ks.fact(CO, "services.lines")
    assert f is not None and f.id == done.fact_id
    assert (f.value["not_offered"], f.source, f.origin_tender, f.status) == (
        ["SOC gestionado"],
        "correction",
        "1",
        "complete",
    )
    with pytest.raises(ValueError):
        tr.resolve(s.id, True, ks)

    s2 = tr.feedback("2", "zona", "", TenderInfo("x", execution_place="Zaragoza"), {})
    assert s2 is not None and s2.key == "delivery.onsite"
    tr.resolve(s2.id, False, ks)
    assert ks.fact(CO, "delivery.onsite") is None
    assert tr.suggestions() == []


def test_a_newer_discard_replaces_the_pending_proposal_for_the_same_key(tr: TrackingStore) -> None:
    tr.feedback("1", "actividad", "", TenderInfo("a", contract_object="A"), {})
    tr.feedback("2", "actividad", "", TenderInfo("b", contract_object="B"), {})
    [only] = tr.suggestions()
    assert only.number == "2"


def test_reasons_that_say_nothing_lasting_make_no_suggestion() -> None:
    info = TenderInfo("x", budget_eur=500000)
    for reason in ("plazo", "capacidad", "solvencia", "otro"):
        assert suggest(reason, info, {}) is None
    # a large contract points at the profile's budget range, not at a minimum
    assert suggest("presupuesto", info, {}, (15000, 600000)) is None
    small = suggest("presupuesto", TenderInfo("x", budget_eur=25785), {}, (15000, 600000))
    assert small is not None and small[1]["min_contract_eur"] == 30000
