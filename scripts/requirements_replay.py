"""Replay the code requirements over the saved analyses with today's profile ($0, no model).

    uv run python scripts/requirements_replay.py

For each analysed tender: the verdicts saved with the analysis vs the verdicts code gives now,
from the same extracted fields, with the live profile (seed + current company facts). Measures
a change to `licita.decide.requirements` or to the company's facts before paying for a
re-analysis; the decision model is not re-run, so a changed verdict is an input it would see.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from licita.config import load_config
from licita.decide.requirements import check_requirements
from licita.extract.citations import Citation, FieldResult
from licita.knowledge import KnowledgeStore
from licita.profile import live_profile, load_profile
from licita.store import Store


def _field(name: str, d: dict[str, object]) -> FieldResult:
    c = d.get("citation")
    citation = None
    if isinstance(c, dict):
        chunk = str(c["chunk"])
        citation = Citation(chunk, chunk.split(":")[0], int(c["page"]), str(c["quote"]))
    return FieldResult(name, d.get("value"), d["check"], citation)  # type: ignore[arg-type]


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    cfg = load_config(Path("config/example.yaml"))
    seed = load_profile(cfg.rules.profile_path)
    ks = KnowledgeStore(cfg.placsp.db_path)
    profile = live_profile(seed, ks.facts(cfg.knowledge.company_id))
    store = Store(cfg.placsp.db_path)
    moved: Counter[str] = Counter()
    for path in sorted(Path("runs/analyses").glob("*.json")):
        a = json.loads(path.read_text("utf-8"))
        fields = {n: _field(n, d) for n, d in a["fields"].items()}
        tender = store.get(a["entry_id"])
        before = {r["name"]: r["verdict"] for r in a["requirements"]}
        after = {r.name: (r.verdict, r.reason) for r in check_requirements(fields, profile, tender)}
        for name in sorted(set(before) | set(after)):
            b, (v, why) = before.get(name, "-"), after.get(name, ("-", ""))
            moved[f"{b} -> {v}"] += 1
            if name == "technical_solvency" or b != v:
                print(f"{path.stem} {name:22} {b:5} -> {v:5} {why[:150]}")
    print("\n" + ", ".join(f"{k}: {n}" for k, n in sorted(moved.items())))


if __name__ == "__main__":
    main()
