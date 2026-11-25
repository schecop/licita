"""`licita coach`: plan by default (what would run, at what cost); `--run` to run it.

The rewritten coach (24 Nov, `licita.coach.specs_loop`, ADR-0007): it diagnoses the dev misses,
edits field specs (a YAML overlay, `licita.extract.specs`), measures each variant in stages,
keeps it by a cell rule fixed before the run, and measures base vs final once on heldout.

The plan states the frozen tenders, the rule, an upper bound of model calls and the expected
cost from the ledger's average per call, checked against the $15 cap. Nothing paid happens
without `--run` (CLAUDE.md: state the cost before any paid sweep). The run never touches
`prompts/field_specs.yaml`: it writes its proposal to runs/coach/ for Pablo to review.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from licita import budget
from licita.coach.measure import load_frozen
from licita.coach.specs_loop import (
    FOR_A_PERSON,
    CellRule,
    heldout_gain,
    labelled_groups,
    run_spec_coach,
)
from licita.config import AppConfig
from licita.evals.labels import load_labels
from licita.extract.extractor import ReadingStyle
from licita.extract.fields import GROUPS
from licita.extract.specs import load_specs, save_specs
from licita.graph import PROMPTS
from licita.llm.factory import LazyLLM
from licita.llm.metered import Call, Metered

RUNS = Path("runs/coach")
# Sonnet 5.5 at $2 / $10 per Mtok: diagnosis ~25K in + ~3K out, a proposal ~8K in + ~3K out
DIAGNOSE_USD = 0.08
PROPOSE_USD = 0.05


def _avg_call_usd(role: str, ledger: Path = budget.LEDGER, default: float = 0.0015) -> float:
    costs = []
    if ledger.exists():
        for line in ledger.read_text("utf-8").splitlines():
            d = json.loads(line)
            if d.get("role") == role:
                costs.append(float(d.get("usd", 0)))
    return sum(costs) / len(costs) if costs else default


def coach_cli(cfg: AppConfig, run: bool) -> int:
    c = cfg.coach
    rule = CellRule(
        wrong_at=c.wrong_at,
        fixed_at=c.fixed_at,
        right_at=c.right_at,
        broken_at=c.broken_at,
        min_fixed=c.min_fixed,
        max_broken=c.max_broken,
        first=c.first,
        repeats=c.repeats,
        base_repeats=c.base_repeats,
        target_only=True,
        confirm=c.confirm,
    )
    dev, dev_skip = load_frozen(cfg, load_labels(split="dev"))
    held, held_skip = load_frozen(cfg, load_labels(split="heldout"))
    # upper bound: every variant measured in full and confirmed, every pattern in another group
    base_calls = rule.baseline_repeats * len(dev) * len(labelled_groups(dev))
    per_pattern = c.variants + int(c.placebo)
    variant_calls = c.max_clusters * per_pattern * (c.repeats + c.confirm) * len(dev)
    held_calls = 2 * c.heldout_repeats * len(held) * min(c.max_clusters, len(GROUPS))
    per_call = _avg_call_usd("extraction")
    coach_usd = DIAGNOSE_USD + c.max_clusters * PROPOSE_USD
    expected = (base_calls + variant_calls + held_calls) * per_call + coach_usd
    print(f"dev: {len(dev)} tenders" + (f" (skipped: {dev_skip})" if dev_skip else ""))
    print(f"heldout: {len(held)} tenders" + (f" (skipped: {held_skip})" if held_skip else ""))
    print(f"keep rule (fixed for the run): {rule}")
    print(
        f"plan, at most: baseline {base_calls} + variants {variant_calls} + heldout {held_calls} "
        f"extraction calls (${per_call:.5f} each, ledger average) + 1 diagnosis and "
        f"{c.max_clusters} proposals ({cfg.llm['coach'].model})"
    )
    print(f"expected at most ${expected:.2f} (early stops cut it), stops at ${c.max_usd:.2f}")
    print(budget.check(Decimal(str(round(expected, 4)))))
    if not run:
        print("dry run: nothing called. `licita coach --run` to run it.")
        return 0
    if not dev or not held:
        print("error: nothing to run on")
        return 1

    calls: list[Call] = []
    ext_choice, coach_choice = cfg.llm["extraction"], cfg.llm["coach"]
    extraction = Metered(
        LazyLLM(ext_choice),
        "extraction",
        ext_choice.usd_per_mtok_in,
        ext_choice.usd_per_mtok_out,
        calls,
    )
    coach = Metered(
        LazyLLM(coach_choice),
        "coach",
        coach_choice.usd_per_mtok_in,
        coach_choice.usd_per_mtok_out,
        calls,
    )

    def spent() -> float:
        return float(sum((x.usd for x in calls), Decimal(0)))

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
    log = RUNS / f"coach-{stamp}.jsonl"
    prompt = (PROMPTS / "extraction.md").read_text("utf-8")
    style = ReadingStyle(cfg.analysis.reading_status, cfg.analysis.reading_xml)
    base_specs = load_specs()

    async def go() -> None:
        try:
            r = await run_spec_coach(
                coach,
                extraction,
                prompt,
                dev,
                rule,
                log,
                base_specs,
                c.max_clusters,
                c.variants,
                spent,
                c.max_usd,
                mode=ext_choice.structured_output,
                style=style,
                max_tokens=cfg.analysis.extraction_max_tokens,
                placebo=c.placebo,
            )
            kinds = [cl.kind for cl in r.clusters]
            print(
                f"diagnosis: {len(r.clusters)} patterns "
                + ", ".join(f"{k} {kinds.count(k)}" for k in sorted(set(kinds)))
            )
            real = [s for s in r.steps if s["kind"] != "placebo"]
            kept = [s for s in real if s.get("kept")]
            print(
                f"dev: {r.baseline.accuracy:.1%} -> {r.final.accuracy:.1%}, {len(kept)}/"
                f"{len(real)} variants passed the rule {r.stopped}"
            )
            controls = len(r.steps) - len(real)
            if r.placebo_kept:
                print(
                    f"  PLACEBO KEPT in {', '.join(r.placebo_kept)}: the rule let noise through "
                    "there, nothing adopted in those patterns"
                )
            else:
                print(
                    f"  placebo: kept 0 of {controls} (the rule rejected every no-change control)"
                )
            for cl in r.clusters:
                if cl.kind in FOR_A_PERSON:
                    where = ", ".join(cl.tenders)
                    print(f"  for Pablo [{cl.kind}] {cl.field}: {cl.pattern} ({where})")
            if r.changed_groups:
                g = await heldout_gain(
                    extraction,
                    prompt,
                    base_specs,
                    r.final_specs,
                    held,
                    r.changed_groups,
                    c.heldout_repeats,
                    c.seed,
                    mode=ext_choice.structured_output,
                    style=style,
                    max_tokens=cfg.analysis.extraction_max_tokens,
                )
                print(
                    f"heldout ({', '.join(g.groups)}): {g.base:.1%} -> {g.final:.1%}, gain "
                    f"{g.gain:+.1%} (95% interval {g.low:+.1%} .. {g.high:+.1%}, n={g.n})"
                )
                with log.open("a", encoding="utf-8") as f:
                    f.write(json.dumps({"event": "heldout", **g.__dict__}) + "\n")
            else:
                print("heldout: not measured, nothing was kept (base and final are the same)")
            proposal = RUNS / f"field_specs-{stamp}.yaml"
            save_specs(r.final_specs, proposal)
            print(f"log {log}; proposal {proposal} (prompts/field_specs.yaml untouched)")
        finally:
            await extraction.aclose()
            await coach.aclose()

    try:
        asyncio.run(go())
    finally:
        print(f"spent ${budget.record(calls, run_id=f'coach-{stamp}'):.4f}")
    return 0
