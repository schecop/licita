"""Typed config from YAML. Tunables and the model per role live here, never in code (rule 7)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ModelChoice(_Strict):
    """Provider and model for one role (screening, extraction, decision, coach, embeddings)."""

    provider: str  # a key of licita.llm.factory.PROVIDERS
    model: str
    # provider-specific request fields, passed through as-is (reasoning effort, thinking)
    options: dict[str, Any] = {}
    # how a role that needs structured output (extraction, decision) gets it: a tool call, or
    # JSON in the text (for models that cannot reason and call tools in the same request, e.g.
    # GPT-5.x on Chat Completions)
    structured_output: Literal["tool", "json"] = "tool"
    # list prices, for the cost of every call (cost per tender analysed, per eval pass)
    usd_per_mtok_in: Decimal = Field(ge=0)
    usd_per_mtok_out: Decimal = Field(ge=0)


class PlacspConfig(_Strict):
    """Feed ingestion. PLACSP is a public service: cache everything, throttle the rest."""

    feed_url: str = (
        "https://contrataciondelestado.es/sindicacion/sindicacion_643/"
        "licitacionesPerfilesContratanteCompleto3.atom"
    )
    cache_dir: Path = Path("data/raw/atom")
    db_path: Path = Path("data/licita.db")
    throttle_seconds: float = Field(default=2.0, ge=1.0)
    max_pages: int = Field(default=20, ge=1)
    # pages the web's «Búscame licitaciones» may read: the newest only (a weekday is ~7 pages of
    # ~15 MB); a full catch-up is `licita ingest`, run on purpose
    search_max_pages: int = Field(default=3, ge=1)
    # largest share of open tenders allowed to miss each field before the audit warns
    # (licita.placsp.audit has the baseline these come from)
    audit_max_missing: dict[str, float] = {
        "title": 0.01,
        "buyer": 0.01,
        "budget_eur": 0.02,
        "estimated_value_eur": 0.02,
        "deadline": 0.02,
        "cpvs": 0.05,
        "nuts": 0.05,
        "documents": 0.10,
        "award_criteria": 0.20,
    }


class RulesConfig(_Strict):
    profile_path: Path = Path("data/company/profile.yaml")
    # fewer days than this to the submission deadline: not enough time to prepare a bid
    min_days_to_deadline: int = Field(default=5, ge=0)


class AnalysisConfig(_Strict):
    """The graph over one tender's pliegos: chunking, retrieval, cascade."""

    pliegos_dir: Path = Path("data/pliegos")  # <entry number>/*.pdf, downloaded in a browser
    chunk_max_chars: int = Field(default=1200, ge=200)
    top_k: int = Field(default=8, ge=1)  # chunks per group query when there is no reranker
    # with a reranker (llm.rerank): each search takes this many hybrid candidates and keeps
    # `rerank_keep`. Measured 22 Nov (scripts/retrieval_eval.py --sweep): 20 candidates hold the
    # labelled clause 99-100% of the time; keeping 6 per search retrieves 94% dev / 96% heldout
    # with ~56 chunks per tender (8: 94% / 97% with 73; 4: 93% / 91% with 39)
    rerank_candidates: int = Field(default=20, ge=1)
    rerank_keep: int = Field(default=6, ge=1)
    # small-to-big (licita.documents.blocks, ADR-0006): the groups with `read_blocks` (solvency)
    # search small chunks and read their parent blocks of up to this many tokens (0: off),
    # `parent_keep` blocks per search: 3 blocks match 6 chunks' recall (94% dev / 96% heldout)
    parent_max_tokens: int = Field(default=2000, ge=0)
    parent_keep: int = Field(default=3, ge=1)
    # output token caps: on the first real run 7 of 48 calls hit 1,500 / 1,000 and lost their
    # tool call (FAILURES.md, 2026-11-20); a cut call is reported as "truncated", never guessed.
    # 4,096 cut the solvency call of 6 of 20 tenders once solvency became nested requirements with
    # a text per criterion (23 Nov): Haiku's thinking counts as output, up to ~3,500 tokens for
    # ~2,000 characters of answer. Output is $0.50/Mtok, so the headroom is nearly free
    extraction_max_tokens: int = Field(default=8192, ge=256)
    # how the extraction call is put (licita.extract.extractor.ReadingStyle, E15): an explicit
    # status per field before its citation and value; the fragments as XML inside <pliego>.
    # On since 24 Nov: no measured gain (within noise), kept for the data/instructions boundary
    # and an explicit "not found" vs "not required"; prompts/extraction.md is written for it
    reading_status: bool = True
    reading_xml: bool = True
    # 2,048 cut a decision that wrote a page of reasoning (20571167, 22 Nov): 4,096 + a short reason
    decision_max_tokens: int = Field(default=4096, ge=256)
    # reasons for and against before the verdict (E18, on since 24 Nov): the one labelled go the
    # base lost in 1 of 3 repeats (Calp) came out go in 3 of 3; prompts/decision.md is written
    # for it (the old one: decision_plain.md, with this off)
    decision_weigh: bool = True
    # each reason against with its clause and company fact; a no-go with one proven excluding
    # requirement discards whatever its confidence (E19, on since 24 Nov: at 0.90, outcome
    # accuracy 43% -> 80% over 3 repeats, no labelled go lost; prompts/decision.md is written
    # for it, the E18 prompt is decision_weigh.md)
    decision_evidence: bool = True
    # the confidence a model no-go needs to discard the tender (24 Nov: nobody reviews by hand).
    # 0.90, Pablo's choice on the E17/E18 curves: no labelled go lost at any threshold >= 0.70
    # with weigh, but only 2 labelled gos; 0.90 keeps a wide margin and costs the company
    # reading (~10 of 20 candidates were no-gos). Raise the confidence, not lower the bar.
    cascade_threshold: float = Field(default=0.9, ge=0, le=1)


class KnowledgeConfig(_Strict):
    """What Licita learns about the company as tenders are resolved (ADR-0004)."""

    company_id: str = "dades-i-codi"
    taxonomy_path: Path = Path("data/company/taxonomy.yaml")
    # company answers that still leave something missing before the fact is stored incomplete
    max_followups: int = Field(default=3, ge=0)
    # days a tender the company threw away stays restorable from the trash (licita.tracking)
    trash_retention_days: int = Field(default=30, ge=1)


class CoachConfig(_Strict):
    """The coach's run (licita.coach.specs_loop, ADR-0007). The keep rule is set before a run
    and never changed during it. 24 Nov: cells, not percentages (the 22 Nov rule, +3 points of
    mean accuracy over every field, could not be met by any one-field fix: one cell ~1 point).
    25 Nov: hardened against an A/A simulation (licita.coach.specs_loop.CellRule, E21)."""

    max_clusters: int = Field(default=4, ge=1)  # spec patterns worked on per run
    variants: int = Field(default=3, ge=1)  # variants proposed per pattern (+ 1 placebo)
    placebo: bool = True  # the A/A control in every pattern: the current spec as a variant
    base_repeats: int = Field(default=8, ge=1)  # the baseline, measured once, judged by all
    repeats: int = Field(default=4, ge=2)  # per variant, in total
    first: int = Field(default=2, ge=1)  # repeats of the first stage (exact early stop)
    confirm: int = Field(default=4, ge=0)  # fresh repeats a passing variant must pass again
    wrong_at: float = Field(default=3 / 8, ge=0, le=1)  # wrong in the baseline: <= 3 of 8
    fixed_at: float = Field(default=1.0, ge=0, le=1)  # fixed: right in 4 of 4 (and confirm)
    right_at: float = Field(default=1.0, ge=0, le=1)  # solid in the baseline: 8 of 8
    broken_at: float = Field(default=0.5, ge=0, le=1)  # broken: a solid cell right <= 2 of 4
    min_fixed: int = Field(default=1, ge=1)  # cells of the edited field fixed
    max_broken: int = Field(default=0, ge=0)  # cells of the group broken
    heldout_repeats: int = Field(default=3, ge=1)
    max_usd: float = Field(default=2.0, gt=0)  # the run stops once this much is spent
    seed: int = 7  # the bootstrap of the heldout interval


class AppConfig(_Strict):
    llm: dict[str, ModelChoice]
    placsp: PlacspConfig = PlacspConfig()
    rules: RulesConfig = RulesConfig()
    analysis: AnalysisConfig = AnalysisConfig()
    knowledge: KnowledgeConfig = KnowledgeConfig()
    coach: CoachConfig = CoachConfig()


def load_config(path: Path = Path("config/local.yaml")) -> AppConfig:
    """`config/local.yaml` (gitignored) if present, else the committed example."""
    if not path.exists():
        path = Path("config/example.yaml")
    return AppConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
