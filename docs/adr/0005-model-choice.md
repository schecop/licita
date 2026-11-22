# ADR-0005: Model per role, chosen with the evals

- **Date:** 2026-11-22
- **Status:** accepted (Pablo, 22 Nov; coach Sonnet 5.5 fixed before its runs)

## Context
Rule 7: no default model; compare 2-3 candidates per role on quality, latency p50/p95 and cost, with evals. The shortlist came from `docs/model-research.md` (Pablo, 16 Nov). Prices were re-checked on 22 Nov (mostly third-party pages citing the providers): GPT-6 Luna $0.10/$0.50, GPT-6.1 Terra $1/$5, Gemini 3.8 Flash $0.75/$3.75 introductory (doubles on 1 Jan 2027).

Verification calls first (one per model, $0.02): Luna on Chat Completions refuses tools with reasoning on (`reasoning_effort: none` needed, also the fair match for Haiku without extended thinking); Terra's tool calls need the Responses API, so on our Chat Completions adapter it was asked JSON in the text; Gemini 3.8 Flash returned 503 "high demand" on every attempt.

## Measurements (`scripts/compare_models.py`, `runs/compare/compare-20261122T172603.json`)
Extraction: every model re-extracts over the same frozen retrieval (the chunks the saved analyses retrieved, after the per-field queries of 22 Nov), 2 repeats (Terra 1), scored per field by the eval's rule; 9 dev + 10 heldout tenders.

| Extraction | dev | heldout | p50 / p95 per call | $ per tender | notes |
|---|---|---|---|---|---|
| **Claude Haiku 5.5** | 77.8% | **81.0%** | 4.7 s / 9.8 s | $0.0057 | contract object 100%, staff 95% (heldout) |
| GPT-6 Luna | 77.8% | 72.5% | 1.8 s / 3.0 s | $0.0020 | object 50%, economic solvency 50% (heldout) |
| GPT-6.1 Terra (JSON in text) | 70.0% | 70.0% | 5.3 s / 15.5 s | $0.0257 | solvency 0%: nested objects malformed in JSON mode |

Decision: each model got the exact decision request of the 16 saved analyses that reached the model.

| Decision | right | needs_info | no decision | auto at ≥95% precision | p50 / p95 | $ per tender |
|---|---|---|---|---|---|---|
| **Claude Haiku 5.5** | 7/16 | 9 | 0 | none reached | 5.5 s / 8.1 s | $0.0008 |
| GPT-6 Luna | 7/16 | 8 | 0 | none reached | 1.8 s / 3.5 s | $0.0002 |
| GPT-6.1 Terra (JSON) | 5/16 | 8 | 3 | none reached | 5.3 s / 7.8 s | $0.0027 |

The saved requests carry the company facts known when each analysis ran, before the answers about partners and staff; so half the cases end in `needs_info` for every model. Good for comparing models with each other, not as an absolute score (the pipeline's own decision accuracy with current facts is 80%, `licita eval`).

## Decision
- **Extraction: Claude Haiku 5.5.** +8.5 points on heldout over Luna at the same list price; Luna is 2.6x faster and cheaper per tender (shorter outputs), but the pipeline runs nightly, so latency does not matter, and Haiku's cost is under a cent per tender.
- **Decision: Claude Haiku 5.5.** Tied with Luna on accuracy; in the verification call Luna's decision quote did not verify, and an uncited decision is never auto-accepted. $0.0008 per decision.
- **Fact extraction (company answers): Claude Haiku 5.5** (not compared: short inputs, $0.0004 per answer).
- **Coach: Claude Sonnet 5.5** (fixed by Pablo before the runs; Terra not tried, see below).
- **Embeddings: the hashing placeholder stays** for now: with the per-field BM25 queries, retrieval recall is 82-84%; a real embedder is the next retrieval experiment, not done this week.
- **Product cost: ~$0.0065 per tender analysed** (extraction + decision with Haiku), ~$0.004 with batch prices.

## Alternatives considered
- **Luna for extraction:** cheapest and fastest; loses 8.5 points on heldout, mostly on the contract object and economic solvency.
- **Terra as a ceiling:** not a fair ceiling here: on Chat Completions it cannot use tools and its JSON broke the nested solvency schema. Measuring it properly needs a Responses API adapter; not worth it within the $15 cap.
- **Gemini 3.8 Flash for the decision:** not measured (503 on every attempt on 22 Nov); its introductory price doubles on 1 Jan 2027, which weakens its case for a nightly job.

## Consequences
- One provider (Anthropic) for every role: one key, one adapter, prompt caching available on the shared chunks.
- Re-run the decision comparison once more tenders are analysed with current facts (needs_info inflates the table) and retry Flash.
- A Responses API adapter would open Terra and Luna with reasoning; revisit if extraction plateaus.
