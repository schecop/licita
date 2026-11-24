"""Where can the feed rules lose a go? ($0, no model, no network)

    uv run python scripts/funnel_audit.py [--today 2026-11-21]

The labelled tenders all passed the rules, so no eval sees a go the rules threw away. This walks
the open (PUB) tenders in the store and, for each rule that fails one, counts how many look like
the company's work anyway: an IT CPV (72, 48) anywhere, or IT words in the title. The deadline
rule is left out (a passed deadline loses nothing); a tender counts under every rule it fails.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

from licita.config import load_config
from licita.placsp.feed import Tender
from licita.profile import load_profile
from licita.rules import screen
from licita.store import Store

IT_WORDS = re.compile(
    r"\b(software|aplicaci[oó]n|aplicativo|plataforma|datos|anal[ií]tica|business intelligence|"
    r"cuadros? de mando|desarrollo|inform[aá]tic|digital|web|portal|cloud|nube|sistema de "
    r"informaci[oó]n|big data|inteligencia artificial|\bia\b|programaci[oó]n|base de datos)",
    re.IGNORECASE,
)


def looks_it(t: Tender) -> str | None:
    codes = {*t.cpvs, *(c for lot in t.lots for c in lot.cpvs)}
    if any(c.startswith(("72", "48")) for c in codes):
        return "IT CPV"
    if IT_WORDS.search(t.title):
        return "IT words"
    return None


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser()
    ap.add_argument("--today", default="2026-11-21")
    args = ap.parse_args()
    now = datetime.combine(
        datetime.fromisoformat(args.today).date(), time(9), ZoneInfo("Europe/Madrid")
    )
    cfg = load_config(Path("config/example.yaml"))
    profile = load_profile(cfg.rules.profile_path)
    store = Store(cfg.placsp.db_path)
    tenders = store.tenders(status="PUB")
    by_rule: dict[str, Counter[str]] = defaultdict(Counter)
    examples: dict[str, list[str]] = defaultdict(list)
    passed = 0
    for t in tenders:
        fails = [
            r
            for r in screen(t, profile, now, 0).results
            if r.verdict == "fail" and r.rule != "deadline"
        ]
        if not fails:
            passed += 1
            continue
        why = looks_it(t)
        for r in fails:
            by_rule[r.rule][why or "not IT"] += 1
            only = len(fails) == 1
            if why and only and len(examples[r.rule]) < 12:
                money = f"€{t.budget_eur:,.0f}" if t.budget_eur is not None else "€?"
                examples[r.rule].append(f"  [{why}] {money:>12}  {t.title[:90]}  · {r.reason[:60]}")
    print(f"{len(tenders)} open tenders · {passed} pass every rule but the deadline\n")
    print(f"{'rule':12} {'not IT':>8} {'IT CPV':>8} {'IT words':>9}")
    for rule, c in sorted(by_rule.items()):
        print(f"{rule:12} {c['not IT']:8} {c['IT CPV']:8} {c['IT words']:9}")
    for rule, lines in examples.items():
        print(f"\nlooks like IT, failed only by `{rule}` (first {len(lines)}):")
        print("\n".join(lines))


if __name__ == "__main__":
    main()
