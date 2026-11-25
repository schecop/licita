"""The coach's keep rule against chance: A/A false keeps and A/B power ($0, no model).

    uv run python scripts/aa_simulation.py

The scenario is the solvency group as the coach's baseline measured it on 25 Nov (E20): 10 dev
tenders, economic solvency 68%, technical 78%, certifications 80%, classification 100%, spread
over solid cells (always right), flaky ones and wrong ones. Per-cell rates were not logged in
that run, so the spread is a plausible one with those field means, not a measured one.

- A/A: 3 variants identical to the baseline (a cluster's variants, as in the loop); any keep is
  noise. Wanted: under 5%.
- A/B: one variant really fixes the target field in one tender (a cell from 0.25 to 0.95), the
  other two do nothing. Wanted: high, for a fix of the size the coach can make.
- Harm: the fix plus a real break (a solid technical-solvency cell from 1.0 to 0.4). Wanted: low.
Both run through `CellRule.hopeless` and `CellRule.judge`, the code the loop runs.
"""

from __future__ import annotations

import sys
from dataclasses import replace

from licita.coach.specs_loop import RULE_E20, Cell, CellRule, simulate

TENDERS = [f"t{i}" for i in range(10)]
# per field, the probability each tender's cell is right (field means as measured in E20)
SCENARIO = {
    "economic_solvency": [1, 1, 1, 1, 1, 1, 0.75, 0.5, 0.3, 0.25],  # 0.68
    "technical_solvency": [1, 1, 1, 1, 1, 1, 1, 0.5, 0.6, 0.7],  # 0.78
    "certifications": [1, 1, 1, 1, 1, 1, 1, 0.75, 0.25, 0.0],  # 0.80
    "classification": [1.0] * 10,
}
TARGET = "economic_solvency"
FIX_TENDER = "t9"  # the cell a real fix moves (p 0.25 -> 0.95)

RULES = {
    "E20 run (24 Nov)": RULE_E20,
    "+ fixes only in the edited field": replace(RULE_E20, target_only=True),
    "+ wrong <= 1/4": replace(RULE_E20, target_only=True, wrong_at=0.25),
    "+ fixed 4/4": replace(RULE_E20, target_only=True, wrong_at=0.25, fixed_at=1.0),
    "6 repeats: fix <=1/6 -> >=5/6, break solid": replace(
        RULE_E20,
        target_only=True,
        wrong_at=1 / 6,
        fixed_at=5 / 6,
        right_at=1.0,
        broken_at=3 / 6,
        first=3,
        repeats=6,
    ),
    "base 8: fix <=3/8 -> 4/4, break 8/8 -> <=2/4": CellRule(confirm=0),
    "base 8: fix <=2/8 -> >=3/4 + confirm 4": CellRule(wrong_at=2 / 8, fixed_at=0.75),
    "chosen: base 8, fix <=3/8 -> 4/4 + confirm 4/4": CellRule(),
}


def base_p() -> dict[Cell, float]:
    return {
        (t, f): float(p) for f, ps in SCENARIO.items() for t, p in zip(TENDERS, ps, strict=True)
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    p = base_p()
    fixed = dict(p) | {(FIX_TENDER, TARGET): 0.95}
    harmful = dict(fixed) | {("t0", "technical_solvency"): 0.4}  # fixes one, breaks a solid one
    head = ("rule", "A/A false keep", "A/B power", "harm kept", "base | variant")
    print(f"{head[0]:48} {head[1]:>15} {head[2]:>10} {head[3]:>10} {head[4]:>14}")
    for name, rule in RULES.items():
        aa = simulate(rule, p, TARGET, [p, p, p], seed=1)
        ab = simulate(rule, p, TARGET, [fixed, p, p], seed=2)
        harm = simulate(rule, p, TARGET, [harmful], seed=3)
        print(
            f"{name:48} {aa.keep_rate:15.1%} {ab.keep_rate:10.1%} {harm.keep_rate:10.1%} "
            f"{rule.baseline_repeats:>3} | {rule.first}+{rule.repeats - rule.first} x 10"
        )


if __name__ == "__main__":
    main()
