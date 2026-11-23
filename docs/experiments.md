# Experiments log

How Licita got better, one question at a time: the hypothesis, the test, the numbers, what we decided and what it fixed. Newest last. Lasting decisions also get an ADR; failures also go in `FAILURES.md`.

**Method, always:** labelled tenders split dev / heldout (10 + 10); a change is chosen on dev and checked on heldout; extraction is measured with repeats, because the same prompt does not give the same answer twice; retrieval recall is free once vectors and rankings are cached. A gain smaller than the noise is no gain.

**Where we started (22 Nov, before this log):** BM25 + a hashing placeholder for embeddings, one-page chunks of ~250 tokens, Haiku 5.5 for extraction and decision. Decisions 80% right on 20 labels; 40 labelled fields wrong.

---

## E1 · Is retrieval the ceiling? The whole pliego in context (22 Nov)
- **Hypothesis:** retrieval misses ~17% of labelled clauses; if the model read the whole pliego (cached once, reused by the five field groups), extraction would improve.
- **Test:** `scripts/full_context_eval.py`, 9 tenders that fit under 100K tokens (Haiku 5.5 bills 5x per token past 100K), 2 repeats, same prompt and scoring.
- **Result:** RAG 83.9% vs whole pliego 81.1%, at 4.4x the cost ($0.024 vs $0.0055 per tender). The longest tender fell from 70% to 45%. Only 11 of 20 tenders fit under 100K at all.
- **Decision:** keep RAG. More text made reading worse. **Also learned:** the prompt cache missed, because each field group sends a different tool schema and tools come first in the cached prefix (FAILURES.md).

## E2 · Why is each wrong field wrong? (22 Nov)
- **Question:** before choosing between better retrieval and a better prompt, how many errors does each cause?
- **Test:** every wrong field classified by code in `licita eval`: retrieval (the labelled quote was not among the chunks shown), reading (it was, and the value is wrong), invented (the pliego asks nothing and the model reported something), unlocatable.
- **Result:** of 40 wrong fields, 17 retrieval, 20 reading, 3 invented, 0 unlocatable. Solvency held 10 of the 20 reading errors.
- **Also fixed:** a tender stopped by a feed rule before extraction counted its 9 fields as wrong (and as retrieval misses); now `not_extracted`, left out of field accuracy.

## E3 · Do real embeddings beat the hashing placeholder? OpenAI (22 Nov)
- **Hypothesis:** the paraphrased fields (place, staff, technical solvency) fail because the "dense" half is a bag of words.
- **Test:** `scripts/retrieval_eval.py`, recall of labelled quotes, text-embedding-3-small vs hashing, both with BM25 and the per-field searches.
- **Result:** 88% vs 83% dev, but 76% vs 82% heldout: noise, in opposite directions. Without the hand-written per-field searches, 64%: embeddings did not replace them either.
- **Decision:** no OpenAI embeddings.

## E4 · Searches worded like the clause they look for (22 Nov)
- **Hypothesis:** keyword lists suit BM25, but an embedding matches a sentence shaped like the passage.
- **Test:** two natural-sentence searches for solvency ("Para acreditar la solvencia técnica el licitador deberá haber ejecutado servicios...").
- **Result:** technical solvency recall 62% -> 88% dev, 80% -> 100% heldout; all fields 83% -> 88% dev, 82% -> 86% heldout. With hashing or OpenAI alike: the gain was the extra searches, not the embedder.
- **Decision:** kept, in `FieldGroup.extra`.

## E5 · Voyage embeddings and a reranker (22-23 Nov)
- **Hypothesis:** a multilingual embedding with query/document modes, plus a reranker that reads query and passage together (and follows an instruction), finds the clause that BM25 and bags of words miss, and tells "the bidder must hold ISO 27001" from "ISO 27001 scores 5 points".
- **Test:** voyage-4 and rerank-2.5 / rerank-3 (free tier), recall on dev and heldout at the same number of chunks shown.
- **Result:** every Voyage variant beat hashing on both splits by 5-10 points; voyage-4 + rerank-2.5: 93% dev, 96% heldout (total 94.7%, best). Dev did not separate the Voyage variants (93-94%).
- **Decision:** BM25 + voyage-4 -> rerank-2.5 (ADR-0006). **Snag:** a MongoDB Atlas key needs the Atlas host (`VOYAGE_BASE_URL`), and an account without a payment method gets 3 requests per minute.

## E6 · Does BM25 still earn its place? (23 Nov)
- **Test:** voyage-4 alone vs BM25 + voyage-4, with and without the reranker.
- **Result:** without the reranker, dropping BM25 costs 11 points dev and 4 heldout (contract object 90% -> 40% dev); with the reranker, 93/95 vs 93/96: the reranker makes up for it.
- **Decision:** keep BM25: free, in memory, and the safety net when the reranker is off or down.

## E7 · How many candidates, and how many to keep? (23 Nov)
- **Test:** hybrid top-N recall (the reranker's ceiling) and recall after reranking keeping k per search.
- **Result:** N=10 99% / 92%, N=20 99% / 100%, N=30 100% / 100%. Keep 4: 93% / 91% (39 chunks per tender); keep 6: 94% / 96% (56); keep 8: 94% / 97% (73).
- **Decision:** 20 candidates, keep 6. What is left (94-96% vs a 99-100% ceiling) is the reranker's error: its instructions are now editable by the coach.

## E8 · Does better retrieval mean better extraction? (23 Nov)
- **Test:** the 20 labelled tenders analysed again (backup of the old analyses kept), `licita eval`.
- **Result:** wrong fields 40 -> 30; retrieval misses 17 -> 2; reading 20 -> 19; invented 3 -> 9 (staff, classification: better chunks show more look-alike text). Decisions 80% -> 75%: one tender of 20, inside the noise of a single pass; the changes came from citation checks and one sensible `needs_info`, not from retrieval.
- **Learned:** retrieval is no longer the bottleneck; reading is, and the model now invents more.

## E9 · Small-to-big: does a bigger reading unit help? Recall first (23 Nov)
- **Hypothesis (Pablo):** one-page chunks of ~250 tokens split tables from their headers and conditions from their amounts ("Se exigirá solvencia..." here, the euros 300 tokens below), and waste the reranker's 32K-token window.
- **Design:** search small chunks (precise matches), lift each hit to its parent block (a whole section, across pages, up to ~2,000 tokens), rerank blocks, read blocks. A block knows where each page starts, so citations keep their exact page.
- **Result, at the tokens the extraction reads:** chunks keep 6: 94% / 96% with 13.3K tokens; blocks keep 1: 85% / 80% with 13.4K; blocks keep 3: 94% / 96% with 35.8K. At equal text, six small chunks cover six places where one block covers one.
- **Open:** recall only proves the labelled sentence arrives, not its context: the extraction has to say.

## E10 · Small-to-big: does reading blocks extract better? (23 Nov)
- **Test:** `scripts/blocks_extraction_eval.py`, 19 tenders, 2 repeats, frozen retrieval, chunks keep 6 vs blocks keep 3.
- **First run:** blocks 68% dev, 39% heldout. Too bad to be reading: one tender extracted again showed right values with every citation `unknown_chunk`; the model wrote `"b8"` for `"PPT:b8"`. Fixed: a shortened id resolves when exactly one chunk ends with it and holds the quote (FAILURES.md).
- **Re-run:** chunks 81.1% dev / 86.0% heldout; blocks 84.4% / 86.0% (noise 1.6 points), at 2.7x the tokens and +43% cost. Per field: technical solvency 56 -> 72 dev, 60 -> 70 heldout; economic solvency +5 on both; execution place 89 -> 72 dev, 95 -> 85 heldout; duration 90 -> 75 heldout.
- **Decision:** blocks for the solvency group only (its clauses spread condition, amount and alternatives; place and duration need one sentence and blocks add look-alike text). Computed from the two runs, since groups extract independently: 83.3% dev, 88.5% heldout, ~20K tokens per tender. Risk noted in ADR-0006: a per-group choice made with 10 tenders per split.

## E11 · The whole pipeline after the retrieval changes (23 Nov)
- **Test:** the 20 tenders analysed again with Voyage, the reranker and blocks for solvency; `licita eval`.
- **Result:**

| | start | Voyage + rerank | + blocks for solvency |
|---|---|---|---|
| decisions right | 80% | 75% | **90%** |
| wrong fields | 40 | 30 | **27** |
| retrieval / reading / invented | 17 / 20 / 3 | 2 / 19 / 9 | 2 / 17 / 8 |
| technical solvency | 53% | 63% | 68% |
| certifications | 68% | 68% | 79% |

- **Cascade:** 14 model decisions auto-accepted, all right, 10% to review; but with 14 cases the Wilson lower bound is ~78%: we cannot claim >= 95%.
- **The two decisions still wrong:** Zona Franca (20836815) is a no-go by the company's own answer: it can put 6 people on a contract and the pliego asks 7 profiles (the label said go: to settle). 20906490 ended in review because the economic solvency quote failed: a vertical signature stamp (CSV, date, time) is merged into the clause's lines by the PDF text extraction, so the model's clean quote is not in the text (PDF parsing; next fix).

## E12 · A stale label and a signature stamp: the two decisions still wrong (23 Nov)
- **Zona Franca (20836815):** the model's no-go was right against what we know of the company (at most 6 people per contract; the pliego binds the bidder to 7 profiles). The label predated that fact: changed to no_go by Pablo. Lesson: a label is judged against the company's facts, and can go stale when a fact arrives.
- **20906490:** the amount was read right, the quote failed: a vertical e-signature stamp in the left margin was merged into the clause's lines by sorted text extraction. It was on 421 of 1,616 pages (14 documents). Fix: read each page clipped to its body, leaving out rotated text in a 12% band at the left or right edge. Every labelled quote still matches the cleaned text.
- **Expected:** fewer `bad_quote` checks wherever stamped pages hold a cited clause. To measure: analyse the 20 tenders again (~$0.15) and `licita eval`.

## Next
- Reading: explicit field status (found / not_required / not_found) against invented values, quote before value, strict tool schemas, solvency examples, and how much Haiku should think.
- PDF parsing: drop rotated margin stamps before chunking.
