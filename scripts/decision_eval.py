"""How the decision is asked: verdict first, or the reasons for and against first (E18).

    uv run python scripts/decision_eval.py          # dry run: plan and expected cost
    uv run python scripts/decision_eval.py --run

Extraction is frozen: every arm decides on the fields the saved analyses extracted
(runs/analyses/), with today's code requirements and the live company profile, exactly as the
graph's `requirements` and `decide` nodes do. Tenders that code decides (a rule, a failed
requirement, unreadable solvency) never reach the model and score the same in every arm. Each
model tender is decided `--repeats` times: the same call does not give the same answer twice,
and the spread of the confidence is half of what this measures.
- base: prompts/decision_plain.md, verdict, confidence, then reason (production until E18);
- weigh: prompts/decision_weigh.md (production E18-E19), `a_favor` and `en_contra` (each a
  requirement the company fails or a judgement) written before the verdict; nothing else
  changed (Pablo's idea);
- weigh_asym: prompts/decision_weigh_asym.md, the same plus the cost of each error stated
  ("ante la duda, no descartes") and a no-go on judgement only capped at 0.8 confidence.
- evidence: prompts/decision.md (production since E19), each reason against with its clause
  and company fact, both checked by code; a proven excluding requirement discards.
Scored as the company sees it (`client_status`): lost gos (the gate), outcome accuracy,
candidates that were no-gos, per repeat; and a vote over the repeats (discard only if every
repeat discards).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from licita import budget
from licita.cli import _knowledge
from licita.config import AppConfig, load_config
from licita.decide.decision import (
    Outcome,
    model_decision,
    render_request,
    unestablished_note,
)
from licita.decide.requirements import check_requirements, unestablished
from licita.documents.chunk import Chunk
from licita.env import load_env
from licita.evals.labels import load_labels
from licita.evals.run import _chunks
from licita.evals.score import TenderScore, threshold_curve
from licita.extract.citations import Citation, FieldResult
from licita.knowledge import Fact, FactKey
from licita.llm.base import LLMClient
from licita.llm.factory import LazyLLM
from licita.llm.metered import Call, Metered
from licita.profile import CompanyProfile, live_profile, load_profile
from licita.store import Store

PROMPTS = Path("prompts")
# arm -> (prompt, weigh, evidence)
ARMS: dict[str, tuple[str, bool, bool]] = {
    "base": ("decision_plain.md", False, False),
    "weigh": ("decision_weigh.md", True, False),
    "weigh_asym": ("decision_weigh_asym.md", True, False),
    # E19: each reason against with its clause and company fact; a no-go with one proven
    # excluding requirement discards whatever its confidence
    "evidence": ("decision.md", True, True),
}
# one decision call in the 20 analyses: ~7K tokens in, ~1.7K out (thinking included), $0.0016;
# the weigh arms write the reasons too (E18: $0.0024-0.0025 a call), evidence their proofs
USD_PER_CALL = {
    "base": Decimal("0.0020"),
    "weigh": Decimal("0.0025"),
    "weigh_asym": Decimal("0.0026"),
    "evidence": Decimal("0.0030"),
}
THRESHOLDS = [0.6, 0.7, 0.8, 0.9, 0.95]


@dataclass
class Case:
    number: str
    split: str
    gold: str
    title: str
    # set when code decides (no model call): (decision, decided_by, needs_info)
    by_code: tuple[str | None, str, bool] | None = None
    request: str = ""
    chunks: dict[str, Chunk] | None = None
    go_unestablished: bool = False  # a go over unestablished solvency is never auto


def _field(name: str, d: dict[str, Any]) -> FieldResult:
    c = d.get("citation")
    citation = None
    if isinstance(c, dict):
        chunk = str(c["chunk"])
        citation = Citation(chunk, chunk.split(":")[0], int(c["page"]), str(c["quote"]))
    return FieldResult(name, d.get("value"), d["check"], citation)


def build_cases(
    cfg: AppConfig, profile: CompanyProfile, facts: list[Fact], catalogue: list[FactKey]
) -> list[Case]:
    store = Store(cfg.placsp.db_path)
    cases = []
    for label in load_labels():
        path = Path("runs/analyses") / f"{label.number}.json"
        if not path.exists() or label.decision is None:
            continue
        a = json.loads(path.read_text("utf-8"))
        case = Case(label.number, label.split, label.decision, a["title"])
        cases.append(case)
        if not a.get("fields"):  # stopped by a feed rule or no documents: as saved
            o = a["outcome"]
            case.by_code = (o["decision"], o["by"], False)
            continue
        fields = {n: _field(n, d) for n, d in a["fields"].items()}
        tender = store.get(a["entry_id"])
        reqs = check_requirements(fields, profile, tender)
        missing = unestablished(fields)
        if any(r.verdict == "fail" for r in reqs):
            case.by_code = ("no_go", "requirements", False)
            continue
        if any(not m.endswith("(not_found)") for m in missing):
            case.by_code = (None, "requirements", False)
            continue
        every = _chunks(cfg, a["entry_id"])
        cited_ids = sorted({f.citation.chunk_id for f in fields.values() if f.citation})
        cited = [every[i] for i in cited_ids if i in every]
        case.request = render_request(
            profile, a["title"], fields, reqs, cited, facts, catalogue
        ) + (unestablished_note(missing) if missing else "")
        case.chunks = {c.id: c for c in cited}
        case.go_unestablished = bool(missing)
    store.close()
    return cases


def _score(case: Case, o: Outcome | None) -> TenderScore:
    if case.by_code is not None:
        decision, by, needs = case.by_code
        return TenderScore(
            case.number, case.split, case.gold, decision, "auto", by, 1.0, True, [], [], needs
        )
    assert o is not None
    return TenderScore(
        case.number,
        case.split,
        case.gold,
        o.decision,
        o.route,
        "model",
        o.confidence,
        o.citation is not None,
        [],
        [],
        bool(o.needs_info),
        o.proven,
    )


async def run_arm(
    cfg: AppConfig,
    name: str,
    cases: list[Case],
    repeats: int,
    keys: list[str],
    sem: asyncio.Semaphore,
    max_tokens: int,
    known: set[str],
) -> tuple[dict[str, list[Outcome]], list[Call]]:
    prompt_file, weigh, evidence = ARMS[name]
    prompt = (PROMPTS / prompt_file).read_text("utf-8")
    choice = cfg.llm["decision"]
    calls: list[Call] = []
    llm: LLMClient = Metered(
        LazyLLM(choice), "decision", choice.usd_per_mtok_in, choice.usd_per_mtok_out, calls
    )

    async def one(case: Case) -> Outcome:
        async with sem:
            assert case.chunks is not None
            return await model_decision(
                llm,
                prompt,
                case.request,
                case.chunks,
                cfg.analysis.cascade_threshold,
                max_tokens,
                keys=keys,
                mode=choice.structured_output,
                weigh=weigh,
                evidence=evidence,
                known=known,
            )

    model = [c for c in cases if c.by_code is None]
    results = await asyncio.gather(*(one(c) for c in model for _ in range(repeats)))
    out: dict[str, list[Outcome]] = {c.number: [] for c in model}
    for i, c in enumerate(m for m in model for _ in range(repeats)):
        out[c.number].append(results[i])
    return out, calls


def summarise(
    name: str, cases: list[Case], outs: dict[str, list[Outcome]], repeats: int
) -> dict[str, Any]:
    per_repeat = []
    for r in range(repeats):
        scores = [_score(c, outs[c.number][r] if c.by_code is None else None) for c in cases]
        per_repeat.append({p.threshold: p for p in threshold_curve(scores, THRESHOLDS)})
    rows = {}
    for t in THRESHOLDS:
        pts = [rep[t] for rep in per_repeat]
        rows[t] = {
            "lost_go_max": max(p.lost_go for p in pts),
            "lost_go_mean": statistics.mean(p.lost_go for p in pts),
            "accuracy_mean": statistics.mean(p.accuracy or 0 for p in pts),
            "accuracy_sd": statistics.pstdev([p.accuracy or 0 for p in pts]),
            "false_candidates_mean": statistics.mean(p.false_candidates for p in pts),
            "pending_mean": statistics.mean(p.pending for p in pts),
        }
    # vote: discard only when every repeat would discard at t (code decisions as they are)
    vote = {}
    for t in THRESHOLDS:
        lost = correct = false_c = pending = 0
        for c in cases:
            if c.by_code is not None:
                st = _score(c, None).status(t)
            else:
                sts = [_score(c, o).status(t) for o in outs[c.number]]
                st = (
                    "discarded"
                    if all(s == "discarded" for s in sts)
                    else "needs_info"
                    if sts.count("needs_info") > len(sts) / 2
                    else "candidate"
                )
            if st == "needs_info":
                pending += 1
            elif st == "discarded":
                lost += c.gold == "go"
                correct += c.gold != "go"
            else:
                correct += c.gold == "go"
                false_c += c.gold != "go"
        vote[t] = {
            "lost_go": lost,
            "accuracy": correct / len(cases),
            "false_candidates": false_c,
            "pending": pending,
        }
    tenders = {
        c.number: [
            {
                "decision": o.decision or ("needs_info" if o.needs_info else None),
                "confidence": o.confidence,
                "cited": o.citation is not None,
                "reason": o.reason,
                "pros": list(o.pros),
                "cons": [
                    {
                        "reason": x.reason,
                        "kind": x.kind,
                        "quote_ok": x.citation is not None,
                        "fact": x.fact_key,
                        "fact_known": x.fact_known,
                        "proven": x.proven,
                    }
                    for x in o.cons
                ],
                "proven": o.proven,
            }
            for o in outs[c.number]
        ]
        for c in cases
        if c.by_code is None
    }
    return {"arm": name, "thresholds": rows, "vote": vote, "tenders": tenders}


def print_report(summaries: list[dict[str, Any]], cases: list[Case]) -> None:
    print("\nper repeat (mean over repeats; lost go: worst repeat)")
    head = ("arm", "thr", "lost go", "accuracy", "cand. no-go", "questions")
    print(f"{head[0]:11} {head[1]:>5} {head[2]:>8} {head[3]:>12} {head[4]:>12} {head[5]:>10}")
    for s in summaries:
        for t, r in s["thresholds"].items():
            print(
                f"{s['arm']:11} {t:5.2f} {r['lost_go_max']:8} "
                f"{r['accuracy_mean']:7.0%} ±{r['accuracy_sd']:3.0%} "
                f"{r['false_candidates_mean']:12.1f} {r['pending_mean']:10.1f}"
            )
    print("\nvote (discard only if every repeat discards)")
    for s in summaries:
        for t, r in s["vote"].items():
            print(
                f"{s['arm']:11} {t:5.2f} {r['lost_go']:8} {r['accuracy']:12.0%} "
                f"{r['false_candidates']:12} {r['pending']:10}"
            )
    print("\nmodel tenders, decision@confidence per repeat (! = no-go on a proven requirement)")
    gold = {c.number: c.gold for c in cases}
    numbers = list(summaries[0]["tenders"])
    for n in numbers:
        cells = []
        for s in summaries:
            reps = s["tenders"][n]
            cells.append(
                " ".join(
                    f"{(x['decision'] or '-')[:5]}@{(x['confidence'] or 0):.2f}"
                    + ("!" if x.get("proven") else "")
                    for x in reps
                )
            )
        print(f"{n} gold {gold[n]:5} | " + " | ".join(f"{c:34}" for c in cells))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--arms", nargs="+", default=list(ARMS), choices=list(ARMS))
    ap.add_argument("--run", action="store_true")
    # production has 4,096; the weigh arms write the reasons too and one was cut: every arm
    # gets the same, larger limit so the comparison is not decided by a cut
    ap.add_argument("--max-tokens", type=int, default=8192)
    a = ap.parse_args()
    load_env()
    cfg = load_config()
    seed = load_profile(cfg.rules.profile_path)
    ks = _knowledge(cfg, seed)
    facts = ks.facts(cfg.knowledge.company_id)
    catalogue = ks.fact_keys()
    profile = live_profile(seed, facts)
    cases = build_cases(cfg, profile, facts, catalogue)
    model = [c for c in cases if c.by_code is None]
    n_calls = len(model) * a.repeats
    cost = sum((USD_PER_CALL[arm] * n_calls for arm in a.arms), Decimal(0))
    print(
        f"{len(cases)} labelled tenders: {len(model)} reach the model, "
        f"{len(cases) - len(model)} decided by code; {a.repeats} repeats, arms {a.arms}: "
        f"{n_calls * len(a.arms)} calls ({cfg.llm['decision'].model})"
    )
    print(f"expected ~${cost:.2f}")
    print(budget.check(cost))
    if not a.run:
        print("dry run: nothing called. --run to run it.")
        return

    async def all_arms() -> list[dict[str, Any]]:
        sem = asyncio.Semaphore(5)
        out = []
        for name in a.arms:
            outs, calls = await run_arm(
                cfg,
                name,
                cases,
                a.repeats,
                [k.key for k in catalogue],
                sem,
                a.max_tokens,
                {f.key for f in facts if f.status == "complete"},
            )
            usd = budget.record(calls, run_id=f"decision-eval-{name}")
            print(f"{name}: {len(calls)} calls, ${usd:.4f}")
            out.append(summarise(name, cases, outs, a.repeats) | {"usd": str(usd)})
        return out

    summaries = asyncio.run(all_arms())
    print_report(summaries, cases)
    out = Path("runs/compare") / f"decision-{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    out.write_text(json.dumps(summaries, indent=1, ensure_ascii=False), "utf-8")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
