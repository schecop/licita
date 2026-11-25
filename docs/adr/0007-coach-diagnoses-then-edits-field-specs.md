# ADR-0007: The coach diagnoses first, edits field specs, and keeps a change by cells

- **Date:** 2026-11-24
- **Status:** accepted

## Context
The first rewrite of the coach (22 Nov) kept 0 of 10 edits in two runs, and Pablo judged it "not useful yet". Reading it again on 24 Nov, four causes, each structural:
1. It edited `prompts/extraction.md`, six generic rules; the rules of each field (what counts as solvency, what is a certification) live in the field descriptions in `licita.extract.fields`, out of its reach.
2. It saw "expected X, got Y" and nothing else: not the passage the model read, not the passage that held the answer, not the miss cause `licita eval` already computes, not how the pipeline works.
3. It had to edit. E16 showed several remaining misses are not prompt-fixable: labels that disagree with each other (a staff commitment counted as solvency in one tender, not in another), values the schema cannot hold (a solvency path only for new companies). Forcing an edit onto those overfits.
4. Its keep rule asked +3 points of mean per-tender accuracy over all fields. One fixed cell (a tender's field) is ~1 point; a perfect one-field fix could not pass.

## Decision
- **Field specs are data:** `prompts/field_specs.yaml` lays descriptions over the code's (`licita.extract.specs`); empty = the code as it is. The coach writes its proposal as such a file in `runs/coach/`; adopting it is a reviewed diff.
- **Diagnose, then edit:** the coach sees, per dev miss, how many of 4 repeats got it right, the passage it cited, the passage with the labelled quote and whether it was shown. It sorts the misses into spec / label_doubt / schema_gap / retrieval / model_noise. Only `spec` is worked on; label doubts and schema gaps are reported for a person, never acted on.
- **Variants of different kinds** (rule, counterexample, rewrite), each a field's whole description; only that field's group is re-extracted.
- **The keep rule counts cells**, fixed before the run. First version (24 Nov): fixes ≥ 1 cell (wrong in the baseline, right in ≥ 3 of 4) and breaks none; it kept a no-change placebo 36% of the time (E21). **Since 25 Nov:** tested against chance before any paid run (`simulate`, an A/A through the loop's own code): a fix only in the edited field, wrong = ≤ 3 of 8 on an 8-repeat baseline, fixed = 4 of 4 and again on 4 fresh repeats, a break only from a cell solid in the baseline; 0.5% false keeps, ~50% power. A placebo variant runs in every pattern of a real run: if it passes, nothing in that pattern is adopted. With 10 dev tenders no gain is significant: this is a screen for one stable fix and no harm; the heldout, measured once with a bootstrap interval, is the test.
- **Staged measurement with an exact stop:** 2 repeats, then 2 more only if the variant can still pass; the stop is arithmetic (a right cell wrong twice can end at most 2/4), not a guess.
- **Retrieval queries are out of this version:** 1 of 17 wrong fields is a retrieval miss (E16), and editing a query means re-running retrieval, so the measurement would no longer be frozen.

## Alternatives considered
- **Keep editing the extraction prompt:** the surface the 22 Nov runs showed does not hold the field rules.
- **A percentage rule with a lower bar (e.g. +1 point):** still mixes every field's noise into one number, and 1 point is one cell either way; counting cells says what happened.
- **Let the coach also edit the decision prompt:** the decision has 15 model tenders and 2 labelled gos; a heldout gain there would be one tender. Scope stays extraction (CLAUDE.md, agreed 22 Nov).

## Consequences
- The log reads as a story: what it diagnosed, what it tried, what each variant fixed or broke, what it left for a person. That is the demo, more than the number.
- The expected heldout gain is small (dev extraction is ~90%; several misses are labels or schema); the README says so, with the interval.
- Revisit: retrieval queries in the coach when retrieval misses come back (new pliegos, new fields); the decision prompt when there are enough labelled gos.
