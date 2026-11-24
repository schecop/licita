"""Compare models per role on the labelled tenders: quality, latency p50/p95, cost per tender.

    uv run python scripts/compare_models.py                    # plan and expected cost, no calls
    uv run python scripts/compare_models.py --run              # run it (paid)
    uv run python scripts/compare_models.py --run --role decision --only haiku,flash

Extraction: each candidate re-extracts over the frozen retrieval of the saved analyses (the same
chunks for every model, as the coach does) and is scored per field by the eval's rule, on dev and
heldout separately. Decision: each candidate gets the exact decision request the saved analysis
sent (same fields, citations, company facts) and is scored against the labelled go / no-go; its
calibration is the share it would auto-accept at the lowest confidence that keeps >= 95%
precision. The table goes to runs/compare/ for the ADR model-choice.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

from licita import budget
from licita.coach.measure import load_frozen, measure
from licita.config import ModelChoice, load_config
from licita.decide.decision import model_decision
from licita.env import load_env
from licita.evals.labels import load_labels
from licita.evals.run import _chunks
from licita.extract.fields import GROUPS
from licita.graph import PROMPTS
from licita.knowledge import KnowledgeStore
from licita.llm.factory import LazyLLM
from licita.llm.metered import Call, Metered

OUT = Path("runs/compare")
TOKENS = {"extraction": (5000, 500), "decision": (6000, 400)}  # rough per call, for the plan


def pct(xs: list[float], q: float) -> float:
    if not xs:
        return 0.0
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def est_call(choice: ModelChoice, role: str) -> float:
    i, o = TOKENS[role]
    return float(choice.usd_per_mtok_in) * i / 1e6 + float(choice.usd_per_mtok_out) * o / 1e6


def calibration(rows: list[tuple[float, bool]], target: float = 0.95) -> tuple[float | None, float]:
    """Lowest threshold whose auto-accepted decisions reach `target` precision, and the share of
    decisions it auto-accepts (0 when none does)."""
    n = len(rows)
    for t in sorted({c for c, _ in rows}):
        auto = [ok for c, ok in rows if c >= t]
        if auto and sum(auto) / len(auto) >= target:
            return t, len(auto) / n if n else 0.0
    return None, 0.0


async def run_extraction(
    cfg: Any, cands: dict[str, ModelChoice], repeats: int
) -> list[dict[str, Any]]:
    prompt = (PROMPTS / "extraction.md").read_text("utf-8")
    dev, _ = load_frozen(cfg, load_labels(split="dev"))
    held, _ = load_frozen(cfg, load_labels(split="heldout"))
    rows = []
    for name, choice in cands.items():
        calls: list[Call] = []
        llm = Metered(
            LazyLLM(choice), "extraction", choice.usd_per_mtok_in, choice.usd_per_mtok_out, calls
        )
        r = 1 if name == "terra" else repeats
        try:
            md = await measure(llm, prompt, dev, r, choice.structured_output)
            mh = await measure(llm, prompt, held, r, choice.structured_output)
        finally:
            await llm.aclose()
        lat = [c.latency_ms for c in calls]
        usd = float(sum((c.usd for c in calls), Decimal(0)))
        budget.record(calls, run_id=f"compare-extraction-{name}")
        rows.append(
            {
                "model": f"{name} ({choice.model})",
                "dev": md.accuracy,
                "heldout": mh.accuracy,
                "noise": md.noise,
                "fields": mh.field_accuracy(),
                "p50_ms": pct(lat, 0.5),
                "p95_ms": pct(lat, 0.95),
                "usd_per_tender": usd / ((len(dev) + len(held)) * r),
                "cut_or_empty": sum(1 for c in calls if c.stop != "end" and c.stop != "tool_use"),
            }
        )
        print(rows[-1])
    return rows


async def run_decision(cfg: Any, cands: dict[str, ModelChoice]) -> list[dict[str, Any]]:
    # the prompt ADR-0005 compared models with (verdict first); production weighs since E18
    system = (PROMPTS / "decision_plain.md").read_text("utf-8")
    ks = KnowledgeStore(cfg.placsp.db_path)
    keys = [k.key for k in ks.fact_keys()]
    ks.close()
    cases = []
    for lb in load_labels():
        p = Path("runs/analyses") / f"{lb.number}.json"
        if not p.exists():
            continue
        a = json.loads(p.read_text("utf-8"))
        call = next((c for c in a.get("calls", []) if c["role"] == "decision"), None)
        if call is None:  # stopped by rules or requirements: no model decision to compare
            continue
        cases.append((lb, call["input"], _chunks(cfg, lb.entry_id)))
    rows = []
    for name, choice in cands.items():
        calls: list[Call] = []
        llm = Metered(
            LazyLLM(choice), "decision", choice.usd_per_mtok_in, choice.usd_per_mtok_out, calls
        )
        sem = asyncio.Semaphore(4)

        async def one(
            case: Any,
            llm: Metered = llm,
            sem: asyncio.Semaphore = sem,
            choice: ModelChoice = choice,
        ) -> Any:
            lb, request, chunks = case
            async with sem:
                return lb, await model_decision(
                    llm,
                    system,
                    request,
                    chunks,
                    cfg.analysis.cascade_threshold,
                    cfg.analysis.decision_max_tokens,
                    keys=keys,
                    mode=choice.structured_output,
                )

        try:
            results = await asyncio.gather(*(one(c) for c in cases))
        finally:
            await llm.aclose()
        right = sum(o.decision == lb.decision for lb, o in results)
        asked = sum(bool(o.needs_info) for _, o in results)
        none = sum(o.decision is None and not o.needs_info for _, o in results)
        cal = [
            (o.confidence or 0.0, o.decision == lb.decision)
            for lb, o in results
            if o.decision and o.citation
        ]
        t, auto = calibration(cal)
        lat = [c.latency_ms for c in calls]
        usd = float(sum((c.usd for c in calls), Decimal(0)))
        budget.record(calls, run_id=f"compare-decision-{name}")
        rows.append(
            {
                "model": f"{name} ({choice.model})",
                "right": f"{right}/{len(results)}",
                "accuracy": right / len(results) if results else 0.0,
                "needs_info": asked,
                "no_decision": none,
                "threshold_95": t,
                "auto_at_95": auto,
                "p50_ms": pct(lat, 0.5),
                "p95_ms": pct(lat, 0.95),
                "usd_per_tender": usd / len(results) if results else 0.0,
            }
        )
        print(rows[-1])
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--role", choices=["extraction", "decision", "all"], default="all")
    ap.add_argument("--only", default="", help="comma-separated candidate names")
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--run", action="store_true")
    a = ap.parse_args()
    load_env()  # keys for the providers; shell variables win
    cfg = load_config()
    spec = yaml.safe_load(Path("config/compare.yaml").read_text("utf-8"))
    only = {s for s in a.only.split(",") if s}
    roles = ["extraction", "decision"] if a.role == "all" else [a.role]
    cands = {
        r: {n: ModelChoice.model_validate(c) for n, c in spec[r].items() if not only or n in only}
        for r in roles
    }
    dev, _ = load_frozen(cfg, load_labels(split="dev"))
    held, _ = load_frozen(cfg, load_labels(split="heldout"))
    n_dec = sum(1 for lb in load_labels() if (Path("runs/analyses") / f"{lb.number}.json").exists())
    total = 0.0
    for r in roles:
        for n, c in cands[r].items():
            if r == "extraction":
                k = (1 if n == "terra" else a.repeats) * (len(dev) + len(held)) * len(GROUPS)
            else:
                k = n_dec
            cost = k * est_call(c, r)
            total += cost
            print(f"{r:10} {n:6} {c.model:20} {k:4} calls  ~${cost:.2f}")
    print(f"expected ~${total:.2f}")
    print(budget.check(Decimal(str(round(total, 4)))))
    if not a.run:
        print("dry run: nothing called. --run to run it.")
        return

    async def go() -> dict[str, Any]:
        out: dict[str, Any] = {}
        if "extraction" in roles:
            out["extraction"] = await run_extraction(cfg, cands["extraction"], a.repeats)
        if "decision" in roles:
            out["decision"] = await run_decision(cfg, cands["decision"])
        return out

    result = asyncio.run(go())
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"compare-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), "utf-8")
    print(f"saved {path}")
    for r, rows in result.items():
        print(f"\n## {r}")
        for row in rows:
            print(
                {
                    k: (round(v, 3) if isinstance(v, float) else v)
                    for k, v in row.items()
                    if k != "fields"
                }
            )
    _ = statistics  # kept for quick ad-hoc stats when editing


if __name__ == "__main__":
    main()
