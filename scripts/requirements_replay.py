"""Replay the code requirements over the saved analyses with today's profile ($0, no model).

    uv run python scripts/requirements_replay.py            # verdicts and citations, compared
    uv run python scripts/requirements_replay.py --write    # also save the new citations

For each analysed tender: the verdicts saved with the analysis vs the verdicts code gives now,
from the same extracted fields, with the live profile (seed + current company facts), and the
chunks rebuilt from the downloaded pliegos (as the graph builds them), so each certification can
cite its own line. Measures a change to `licita.decide.requirements` or to the company's facts
before paying for a re-analysis; the decision model is not re-run, so a changed verdict is an
input it would see.

`--write` saves only what code alone decides: the requirements' citations, and the outcome's
citation when the requirements decided it. A tender whose verdicts moved is never written (its
decision would need the graph again); the script says which.

Every certification requirement's quote is also checked to name its certification: a quote
that does not is the 26 Nov failure (FAILURES.md), reported as BAD.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from licita.config import AnalysisConfig, load_config
from licita.decide.requirements import Requirement, _names, check_requirements
from licita.documents.blocks import CHARS_PER_TOKEN, parent_blocks
from licita.documents.chunk import Chunk, chunk_pages
from licita.documents.pdf import read_pdf
from licita.extract.citations import Citation, FieldResult
from licita.knowledge import KnowledgeStore
from licita.profile import live_profile, load_profile
from licita.store import Store


def _field(name: str, d: dict[str, Any]) -> FieldResult:
    c = d.get("citation")
    citation = None
    if isinstance(c, dict):
        chunk = str(c["chunk"])
        citation = Citation(chunk, chunk.split(":")[0], int(c["page"]), str(c["quote"]))
    return FieldResult(name, d.get("value"), d["check"], citation)


def _chunks(a: AnalysisConfig, number: str) -> dict[str, Chunk]:
    """The chunks and blocks the graph's `retrieve` builds, so saved chunk ids resolve."""
    out: dict[str, Chunk] = {}
    for path in sorted((a.pliegos_dir / number).glob("*.pdf")):
        pages = read_pdf(path)
        for c in chunk_pages(path.stem, pages, a.chunk_max_chars):
            out[c.id] = c
        if a.parent_max_tokens:
            for b in parent_blocks(path.stem, pages, a.parent_max_tokens * CHARS_PER_TOKEN):
                out[b.id] = b
    return out


def _cite(c: Citation | None) -> dict[str, Any] | None:
    return None if c is None else {"chunk": c.chunk_id, "page": c.page, "quote": c.quote}


def _bad(r: Requirement) -> bool:
    """A certification requirement whose quote does not name its certification."""
    if not r.name.startswith("certification ") or r.citation is None:
        return False
    return not _names(r.citation.quote, r.name.removeprefix("certification "))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="save the new citations")
    ap.add_argument("--analyses", type=Path, default=Path("runs/analyses"))
    args = ap.parse_args()
    cfg = load_config(Path("config/example.yaml"))
    seed = load_profile(cfg.rules.profile_path)
    ks = KnowledgeStore(cfg.placsp.db_path)
    profile = live_profile(seed, ks.facts(cfg.knowledge.company_id))
    store = Store(cfg.placsp.db_path)
    moved: Counter[str] = Counter()
    bad_before = bad_after = cited_changed = written = 0
    for path in sorted(args.analyses.glob("*.json")):
        a = json.loads(path.read_text("utf-8"))
        fields = {n: _field(n, d) for n, d in a["fields"].items()}
        tender = store.get(a["entry_id"])
        chunks = _chunks(cfg.analysis, path.stem)
        reqs = check_requirements(fields, profile, tender, chunks)
        before = {r["name"]: r for r in a["requirements"]}
        after = {r.name: r for r in reqs}
        same = True
        for name in sorted(set(before) | set(after)):
            b = before.get(name, {}).get("verdict", "-")
            r = after.get(name)
            v = r.verdict if r else "-"
            moved[f"{b} -> {v}"] += 1
            if b != v:
                same = False
                print(f"{path.stem} {name[:40]:40} {b:5} -> {v:5} {(r.reason if r else '')[:110]}")
            old = before.get(name, {}).get("citation")
            old_r = Requirement(
                name, "open", "", _field(name, {"check": "x", "citation": old}).citation
            )
            bad_before += _bad(old_r)
            if r is not None:
                bad_after += _bad(r)
                if _cite(r.citation) != old:
                    cited_changed += 1
                    q = (old or {}).get("quote", "")[:60]
                    new = r.citation.quote[:70] if r.citation else None
                    page = r.citation.page if r.citation else "-"
                    print(f"{path.stem} {name[:40]:40} cite: {q!r} -> p.{page} {new!r}")
                if _bad(r):
                    print(f"{path.stem} {name[:40]:40} BAD: {r.citation.quote[:80]!r}")  # type: ignore[union-attr]
        if args.write and same:
            a["requirements"] = [
                {
                    "name": r.name,
                    "verdict": r.verdict,
                    "reason": r.reason,
                    "citation": _cite(r.citation),
                }
                for r in reqs
            ]
            o = a["outcome"]
            failed = [r for r in reqs if r.verdict == "fail"]
            if o.get("by") == "requirements" and failed:
                o["citation"] = _cite(failed[0].citation)
            path.write_text(json.dumps(a, ensure_ascii=False, indent=1), "utf-8")
            written += 1
        elif args.write:
            print(f"{path.stem}: verdicts moved, not written (re-run the graph)")
    print("\n" + ", ".join(f"{k}: {n}" for k, n in sorted(moved.items())))
    print(
        "certification quotes not naming their certification: "
        f"{bad_before} saved -> {bad_after} now"
    )
    print(
        f"citations changed: {cited_changed}"
        + (f"; analyses written: {written}" if args.write else "")
    )


if __name__ == "__main__":
    main()
