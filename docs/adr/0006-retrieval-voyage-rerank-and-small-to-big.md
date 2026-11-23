# ADR-0006: Retrieval with Voyage, a reranker, and parent blocks for solvency

- **Date:** 2026-11-23
- **Status:** accepted (Pablo, 22-23 Nov)

## Context
The audit of 22 Nov (`docs/audit-2026-11-22.md`) found that the "hybrid" search was BM25 plus a hashing bag of words, and that 17 of 40 wrong labelled fields came from retrieval (the labelled clause never reached the extraction). Pablo also asked whether one-page chunks of ~250 tokens split tables from their headers and conditions from their amounts. Every option below was measured on the 20 labelled tenders, chosen on dev and checked on heldout; recall with `scripts/retrieval_eval.py` (free once vectors and rankings are cached), extraction with `scripts/blocks_extraction_eval.py`.

## Decision
```
search   BM25 + voyage-4 (input_type query/document), fused by rank (RRF)  over ~250-token chunks
         -> 20 candidates per search
rerank   rerank-2.5 with one Spanish instruction per search (FieldGroup.rerank)
keep     6 chunks per search; for the solvency group, 3 parent blocks per search
read     chunks, or parent blocks (whole sections up to ~2,000 tokens, across pages) for solvency
```
Config: `llm.embeddings` voyage-4, `llm.rerank` rerank-2.5, `analysis.rerank_candidates: 20`, `rerank_keep: 6`, `parent_max_tokens: 2000`, `parent_keep: 3`; `FieldGroup.read_blocks` on for solvency only. Citations name a chunk or a block; a block knows where each page starts, so a quote keeps its exact page.

## Measurements
Retrieval recall of labelled quotes (dev / heldout):

| | dev | heldout |
|---|---|---|
| BM25 + hashing, per-field searches (before) | 83% | 82% |
| + two natural-sentence solvency searches | 88% | 86% |
| BM25 + OpenAI text-embedding-3-small | 88% | 76% |
| BM25 + voyage-4 | 94% | 90% |
| voyage-4 without BM25 | 83% | 86% |
| **BM25 + voyage-4 -> rerank-2.5, keep 6** | **94%** | **96%** |
| voyage-4 without BM25 -> rerank-2.5 | 93% | 95% |

Candidates (hybrid top N holds the quote): N=10 99% / 92%, **N=20 99% / 100%**, N=30 100% / 100%. Keep after rerank: 4 -> 93% / 91% (39 chunks per tender), **6 -> 94% / 96% (56)**, 8 -> 94% / 97% (73).

Extraction (19 tenders that reach it, 2 repeats, Haiku 5.5, frozen retrieval):

| | dev | heldout | tokens read | $ / tender |
|---|---|---|---|---|
| chunks, keep 6 | 81.1% | 86.0% | 13.3K | 0.0063 |
| blocks for every group, keep 3 | 84.4% | 86.0% | 35.8K | 0.0090 |
| **blocks for solvency only** (computed from the two runs: groups extract independently) | **83.3%** | **88.5%** | ~20K | ~0.0072 |

Blocks raised technical solvency 56% -> 72% dev, 60% -> 70% heldout, and economic solvency +5 on both; they lowered execution place (89% -> 72% dev, 95% -> 85% heldout) and duration on heldout.

## Alternatives considered
- **OpenAI embeddings:** no measurable gain over the hashing placeholder; dropped. The adapter stays (`provider: openai`).
- **Dense only (no BM25):** 11 points worse without the reranker; equal with it. BM25 stays: free, in memory, and the safety net when the reranker is off or down.
- **The whole pliego in context (22 Nov):** 81.1% vs 83.9% for RAG on the 9 tenders that fit under 100K tokens, at 4x the cost; more text made reading worse.
- **Bigger chunks for everything:** at the same tokens read, one 2,000-token block covers one place where six chunks cover six (blocks keep 1: 85% / 80% recall); blocks everywhere cost 2.7x the tokens for +3 dev and a tie on heldout.
- **Blocks for solvency only, chosen per group:** chosen. The hypothesis (solvency clauses put the condition, the amount and the "o bien" apart) was stated before measuring, but the per-group choice was made with 10 tenders per split: risk of overfitting, to re-check when more tenders are labelled.

## Consequences
- A second provider (Voyage, via MongoDB Atlas: `VOYAGE_BASE_URL`), and two local caches (`data/embeddings.db`, `data/rerank.db`) that make re-runs free.
- Cost per tender rises by ~$0.01 at list price for embeddings and reranking; the first 200M Voyage tokens per account are free (~1,000 tenders), so the ledger, which records list price, over-counts.
- The coach can now edit the rerank instructions with a field's query and prompt (one unit per proposal).
- Reading, not retrieval, is now the bottleneck: after the change 2 of 30 wrong fields are retrieval misses.
- Revisit: block size and keep for solvency; a parser that keeps table columns and ticked boxes (pymupdf4llm or similar) for the cuadro de características.
