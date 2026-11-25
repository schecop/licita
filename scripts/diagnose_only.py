"""The coach's diagnosis alone, on the dev misses as they are now (E22 check).

    uv run python scripts/diagnose_only.py          # plan and cost
    uv run python scripts/diagnose_only.py --run

Measures dev (the groups with labels, `--repeats` times) with the current pipeline and asks the
coach to diagnose the misses. Nothing is proposed or edited. Checks two things from E20b: whether
the ticked boxes now in the text fix 20823692's economic solvency, and whether the diagnosis,
now with the labellers' notes and a `parsing` category, still files right labels as doubtful.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from licita import budget
from licita.coach.measure import load_frozen, measure
from licita.coach.specs_loop import diagnose, diagnose_request, labelled_groups
from licita.config import load_config
from licita.env import load_env
from licita.evals.labels import load_labels
from licita.extract.extractor import ReadingStyle
from licita.extract.specs import apply_specs, load_specs
from licita.graph import PROMPTS
from licita.llm.factory import LazyLLM
from licita.llm.metered import Call, Metered

# ledger: a labelled-group extraction call ~$0.0015 (solvency, read as blocks, ~$0.003); the
# diagnosis ~25K tokens in, ~3K out on Sonnet 5.5
USD_PER_CALL = Decimal("0.002")
DIAGNOSE_USD = Decimal("0.10")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--run", action="store_true")
    # a previous output: its measured misses (the coach's request) are reused, only the
    # diagnosis runs again, so a change to the diagnose prompt is compared on the same input
    ap.add_argument("--reuse", type=Path)
    a = ap.parse_args()
    load_env()
    cfg = load_config()
    dev, skipped = load_frozen(cfg, load_labels(split="dev"))
    groups = labelled_groups(dev)
    prev = json.loads(a.reuse.read_text("utf-8")) if a.reuse else None
    calls_n = 0 if prev else a.repeats * len(dev) * len(groups)
    cost = USD_PER_CALL * calls_n + DIAGNOSE_USD
    print(f"dev {len(dev)} (skipped {skipped}), groups {sorted(groups)}, {a.repeats} repeats")
    print(f"{calls_n} extraction calls + 1 diagnosis: expected ~${cost:.2f}")
    print(budget.check(cost))
    if not a.run:
        print("dry run: nothing called. --run to run it.")
        return
    calls: list[Call] = []
    ext, co = cfg.llm["extraction"], cfg.llm["coach"]
    extraction = Metered(
        LazyLLM(ext), "extraction", ext.usd_per_mtok_in, ext.usd_per_mtok_out, calls
    )
    coach = Metered(LazyLLM(co), "coach", co.usd_per_mtok_in, co.usd_per_mtok_out, calls)
    specs = load_specs()
    style = ReadingStyle(cfg.analysis.reading_status, cfg.analysis.reading_xml)

    async def go() -> dict[str, object]:
        try:
            if prev is not None:
                found = await diagnose(coach, str(prev["request"]))
                again: dict[str, object] = dict(prev)
                again["clusters"] = [asdict(c) for c in found or []]
                again["reused"] = str(a.reuse)
                return again
            m = await measure(
                extraction,
                (PROMPTS / "extraction.md").read_text("utf-8"),
                dev,
                a.repeats,
                ext.structured_output,
                cfg.analysis.extraction_max_tokens,
                style=style,
                groups=apply_specs(specs),
                only=groups,
            )
            cells = {f"{t}/{n}": v for t, fs in m.per_tender.items() for n, v in fs.items()}
            request = diagnose_request(m, specs, a.repeats, 0.75)
            found = await diagnose(coach, request)
            return {
                "accuracy": m.accuracy,
                "fields": m.field_accuracy(),
                "cells": cells,
                "request": request,
                "clusters": [asdict(c) for c in found or []],
            }
        finally:
            await extraction.aclose()
            await coach.aclose()

    try:
        out = asyncio.run(go())
    finally:
        print(f"spent ${budget.record(calls, run_id='diagnose-only'):.4f}")
    cells = out["cells"]
    assert isinstance(cells, dict)
    print(f"\ndev accuracy {out['accuracy']:.1%}")
    for k in ("20823692/economic_solvency", "20935452/economic_solvency"):
        print(f"  {k}: right in {cells.get(k, 0):.0%} of repeats")
    print("\ndiagnosis:")
    for c in out["clusters"]:  # type: ignore[attr-defined]
        print(f"- [{c['kind']}] {c['field']} {c['tenders']}: {c['pattern']}")
        print(f"    evidence: {c['evidence']}")
    path = Path("runs/coach") / f"diagnose-{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
    print(f"\nsaved {path}")


if __name__ == "__main__":
    main()
