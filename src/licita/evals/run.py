"""`licita eval`: score the saved analyses against the done labels and print the numbers.

No model is called: an analysis is made once (`licita analyse`, paid) and scored as often as the
labels change. The pliegos are re-chunked to find each labelled quote; chunking is deterministic,
so the chunk ids match the ones the analysis saw as long as the chunking code and
`analysis.chunk_max_chars` have not changed since (a mismatch shows up as unlocatable quotes).
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from licita.config import AppConfig
from licita.documents.blocks import CHARS_PER_TOKEN, parent_blocks
from licita.documents.chunk import Chunk, chunk_pages
from licita.documents.pdf import read_pdf
from licita.documents.source import local_documents
from licita.evals.labels import Split, load_labels
from licita.evals.score import (
    Report,
    TenderScore,
    report,
    score_tender,
    threshold_curve,
    wilson_lower,
)

EVALS = Path("runs/evals")


def _chunks(cfg: AppConfig, entry_id: str) -> dict[str, Chunk]:
    """Every chunk of the tender's pliegos by id, and its parent blocks when small-to-big is on
    (a saved analysis may cite either)."""
    a = cfg.analysis
    out: dict[str, Chunk] = {}
    for pdf in local_documents(a.pliegos_dir, entry_id):
        pages = read_pdf(pdf)
        for c in chunk_pages(pdf.stem, pages, a.chunk_max_chars):
            out[c.id] = c
        if a.parent_max_tokens:
            for b in parent_blocks(pdf.stem, pages, a.parent_max_tokens * CHARS_PER_TOKEN):
                out[b.id] = b
    return out


def _pct(v: float | None) -> str:
    return "  —" if v is None else f"{v:4.0%}"


def print_report(r: Report, production: float) -> None:
    s = r.summary()
    print(f"\n{s['tenders']} tenders · decision accuracy {_pct(s['decision_accuracy'])}")
    print(
        f"code no-gos: {s['code_decisions']}, precision {_pct(s['code_precision'])} "
        f"(Wilson low {_pct(s['code_precision_wilson_low'])})"
    )
    print("\nfield                  n  value  page  retrieved@k")
    for name, f in r.field_table().items():
        print(
            f"{name:20} {f['n']:3}  {_pct(f['value'])}  {_pct(f['located'])}  "
            f"{_pct(f['retrieved'])} (n={f['retrieved_n']})"
        )
    print(
        f"\nwhat the company sees ({s['labelled_go']} labelled go), by the confidence a model "
        "no-go needs to discard"
    )
    print("threshold  lost go  discarded  candidates (no-go)  questions  accuracy")
    for p in r.curve:
        marks = []
        if p.threshold == r.threshold:
            marks.append("lowest that loses no go")
        if p.threshold == production:
            marks.append("in config")
        print(
            f"{p.threshold:9.2f}  {p.lost_go:7}  {p.discarded:9}  {p.candidates:10} "
            f"({p.false_candidates:2})     {p.pending:9}  {_pct(p.accuracy):>8}"
            + (f"   <= {', '.join(marks)}" if marks else "")
        )
    if r.threshold is None:
        print("no threshold keeps every labelled go: the gate fails at any threshold")
    causes = r.causes()
    if causes:
        kinds = ["retrieval", "reading", "invented", "unlocatable", "not_extracted"]
        print("\nwrong fields by cause      " + "  ".join(f"{k:>11}" for k in kinds))
        for name, row in sorted(causes.items(), key=lambda kv: kv[0] == "TOTAL"):
            print(f"{name:26} " + "  ".join(f"{row.get(k, 0):11}" for k in kinds))
    if s["unlocatable_quotes"]:
        print(f"\nwarning: {s['unlocatable_quotes']} labelled quotes found in no chunk")


def _tender_lines(scores: list[TenderScore], threshold: float) -> None:
    """Each tender as the company sees it at the threshold in config (? = waiting for it)."""
    print("\ntender     gold   model  company     by            conf  wrong fields")
    for t in scores:
        wrong = [f.name for f in t.fields if not f.correct]
        ok = t.outcome_correct(threshold)
        mark = "?" if ok is None else " " if ok else "✗"
        conf = f"{t.confidence:.2f}" if t.confidence is not None else "  — "
        print(
            f"{mark}{t.number}  {t.gold_decision:6} {t.decision or '—':6} "
            f"{t.status(threshold):11} {t.decided_by:13} {conf}  {', '.join(wrong) or '-'}"
        )


def run_eval(
    cfg: AppConfig,
    split: Split | None,
    labels_dir: Path = Path("data/labels"),
    analyses_dir: Path = Path("runs/analyses"),
) -> int:
    labels = load_labels(labels_dir, split)
    drafts = len(load_labels(labels_dir, split, drafts=True)) - len(labels)
    print(f"{len(labels)} labels done ({split or 'all splits'}), {drafts} still drafts")
    checked = [f.checked for lb in labels for f in lb.fields.values()]
    if checked:
        kept = checked.count("confirmed") / len(checked)
        print(f"fields confirmed as drafted: {kept:.0%} (corrected {1 - kept:.0%})")
        if kept > 0.9:
            print("warning: nearly every field kept the model's draft; check for anchoring")
    scores, missing = [], []
    for label in labels:
        path = analyses_dir / f"{label.number}.json"
        if not path.exists():
            missing.append(label.number)
            continue
        analysis = json.loads(path.read_text("utf-8"))
        scores.append(score_tender(label, analysis, _chunks(cfg, label.entry_id)))
    if missing:
        print(f"not analysed yet (run `licita analyse`): {', '.join(missing)}")
    if not scores:
        return 0
    r = report(scores)
    production = cfg.analysis.cascade_threshold
    _tender_lines(scores, production)
    print_report(r, production)
    at = next(p for p in threshold_curve(scores, [production]) if p.threshold == production)
    verdict = "PASSED" if at.passes_gate else f"FAILED: {at.lost_go} labelled go discarded"
    low = wilson_lower(at.correct, at.n)
    print(
        f"\nGATE at the threshold in config ({production:.2f}): {verdict}\n"
        f"outcome accuracy {_pct(at.accuracy)} ({at.correct}/{at.n}, Wilson low {_pct(low)}) · "
        f"{at.pending} waiting for the company · {at.false_candidates} candidates were no-gos"
    )
    EVALS.mkdir(parents=True, exist_ok=True)
    out = EVALS / f"eval-{split or 'all'}-{datetime.now(UTC):%Y%m%dT%H%M%S}.json"
    data: dict[str, Any] = {
        "split": split,
        "summary": r.summary(),
        "fields": r.field_table(),
        "causes": r.causes(),
        "thresholds": [
            asdict(p) | {"accuracy": p.accuracy, "passes_gate": p.passes_gate} for p in r.curve
        ],
        "production_threshold": production,
        "tenders": [asdict(t) for t in scores],
    }
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), "utf-8")
    print(f"\nsaved {out}")
    return 0 if at.passes_gate else 1
