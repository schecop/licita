"""`licita coach`: plan by default (what would run, at what cost); `--run` to run it.

The plan states the frozen dev and heldout tenders, the keep rule, the number of model calls and
the expected cost from the ledger's average cost per extraction call, and checks it against the
$15 cap. Nothing paid happens without `--run` (CLAUDE.md: state the cost before any paid sweep).
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from licita import budget
from licita.coach.loop import KeepRule, heldout_gain, run_coach
from licita.coach.measure import load_frozen
from licita.config import AppConfig
from licita.evals.labels import load_labels
from licita.extract.extractor import ReadingStyle
from licita.extract.fields import GROUPS
from licita.graph import PROMPTS
from licita.llm.factory import LazyLLM
from licita.llm.metered import Call, Metered

RUNS = Path("runs/coach")
COACH_CALL_USD = 0.02  # ~6k tokens in, ~1k out at the coach model's price; refined after a run


def _avg_call_usd(role: str, ledger: Path = budget.LEDGER, default: float = 0.001) -> float:
    costs = []
    if ledger.exists():
        for line in ledger.read_text("utf-8").splitlines():
            d = json.loads(line)
            if d.get("role") == role:
                costs.append(float(d.get("usd", 0)))
    return sum(costs) / len(costs) if costs else default


def coach_cli(cfg: AppConfig, run: bool) -> int:
    c = cfg.coach
    rule = KeepRule(c.min_gain, c.z, c.max_field_drop)
    dev, dev_skip = load_frozen(cfg, load_labels(split="dev"))
    held, held_skip = load_frozen(cfg, load_labels(split="heldout"))
    groups = len(GROUPS)
    dev_calls = (1 + c.iterations) * len(dev) * groups * c.repeats
    held_calls = 2 * len(held) * groups * c.repeats
    per_call = _avg_call_usd("extraction")
    expected = (dev_calls + held_calls) * per_call + c.iterations * COACH_CALL_USD
    print(
        f"dev: {len(dev)} tenders"
        + (f" (skipped, no replayable analysis: {dev_skip})" if dev_skip else "")
    )
    print(f"heldout: {len(held)} tenders" + (f" (skipped: {held_skip})" if held_skip else ""))
    print(f"keep rule (fixed for the run): {rule}")
    print(
        f"plan: {c.iterations} edits x {c.repeats} repeats -> {dev_calls} dev + "
        f"{held_calls} heldout "
        f"extraction calls (${per_call:.5f} each, ledger average) + {c.iterations} coach calls"
    )
    print(f"expected ${expected:.2f}, stops at ${c.max_usd:.2f}")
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
    base = (PROMPTS / "extraction.md").read_text("utf-8")

    async def go() -> None:
        try:
            result = await run_coach(
                coach,
                extraction,
                base,
                dev,
                rule,
                c.iterations,
                c.repeats,
                log,
                spent,
                c.max_usd,
                mode=ext_choice.structured_output,
                style=ReadingStyle(cfg.analysis.reading_status, cfg.analysis.reading_xml),
                max_tokens=cfg.analysis.extraction_max_tokens,
            )
            print(
                f"dev: {result.baseline.accuracy:.1%} -> {result.final.accuracy:.1%}, "
                f"{sum(s['kept'] for s in result.steps)}/{len(result.steps)} edits kept "
                f"{result.stopped}"
            )
            g = await heldout_gain(
                extraction,
                base,
                result.final_prompt,
                held,
                c.repeats,
                c.seed,
                mode=ext_choice.structured_output,
                style=ReadingStyle(cfg.analysis.reading_status, cfg.analysis.reading_xml),
                max_tokens=cfg.analysis.extraction_max_tokens,
            )
            print(
                f"heldout: {g.base:.1%} -> {g.final:.1%}, gain {g.gain:+.1%} "
                f"(95% interval {g.low:+.1%} .. {g.high:+.1%}, n={g.n})"
            )
            with log.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"event": "heldout", **g.__dict__}) + "\n")
            (RUNS / f"prompt-{stamp}.md").write_text(result.final_prompt, "utf-8")
            print(
                f"log {log}; final prompt {RUNS / f'prompt-{stamp}.md'} "
                "(prompts/extraction.md untouched)"
            )
        finally:
            await extraction.aclose()
            await coach.aclose()

    try:
        asyncio.run(go())
    finally:
        print(f"spent ${budget.record(calls, run_id=f'coach-{stamp}'):.4f}")
    return 0
