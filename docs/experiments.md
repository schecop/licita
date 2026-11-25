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

## E13 · Are the remaining misreadings the model, or the fields' definitions? (23 Nov)
- **Question (Pablo):** why are fields still misread: chunking or retrieval? `licita eval`: of 27 wrong fields, 3 retrieval, 16 reading, 8 invented. Retrieval and chunking can move at most 3.
- **Five cases read in the PDFs:** in four the model read the clause right and the field's definition failed it. A classification offered "en sustitución de la solvencia" read as required (20906490). A degree asked as one of two means of technical solvency also reported as required staff (20957352): two fields claimed it. "Alguno o algunos" of turnover and a bank report, plus a mandatory insurance (20957105): a flat any_of cannot say "(A or B) and C"; the 600.000 € was in another section the clause pointed to. A partner level and a product catalogue required "de forma acumulativa", with the label and the model splitting them differently (20957685). One real misreading: "No se prevé" prórroga read as "no maximum duration" (20906490, whose label was itself a guess).
- **Change (boundaries agreed with Pablo):** each requirement in one field only; "null with a quote" only when the pliego declares there is none. Classification `{status: required | alternative | not_required}`, only `required` a requirement. Solvency as requirements, all mandatory, each with its alternatives, and a short `text` per criterion (`licita.extract.solvency` reads the old flat shape too). Required staff excludes degrees asked as solvency, budget-only profiles and a bare "responsable del contrato"; certifications are the company's (partner levels included), not the product's (→ technical `other`) nor the staff's (→ required staff). Max duration: no extension means the initial term; an end date is not months. A remote or contractor-premises place is a value.
- **Labels changed** (8 fields in 6 tenders; Pablo's go): 20906490 duration 12 → null and classification alternative; 20967453 classification alternative; 20957310 place → remote; 20957685 partner level moved from technical solvency to certifications; 20957105 economic solvency as two requirements, the insurance with its formula and its figure (either scores); 20957998 staff → null (budget-only profiles). The scorer: solvency compared as requirements, certifications without what the model adds in brackets, classification by required or not.
- **Effect of measuring better alone** (saved analyses, $0): wrong fields 27 → 24, decisions 95% unchanged.
- **Hypothesis:** with the new definitions, the 8 wrong fields they target (classification ×2, staff ×4, 20957685 certifications, 20957105 economic) and the stamp-fixed quote go right: ~24 → 12-14, what is left mostly secondary solvency criteria without an amount. To measure: the 20 analysed again (~$0.18), `licita eval`.
- **First run, not a measure:** 6 of 20 solvency calls cut at 4,096 output tokens (FAILURES.md): decisions 60%. Limit raised to 8,192, the 6 run again: wrong fields 24 → 27, decisions 95% → 85%. 11 targeted fields fixed, 14 new errors, and 6 of those one pattern: **the nested shape made the model split one means into several requirements** (a `staff` per profile, an `other` per bullet, the same turnover twice; 20823692 went from 2 criteria to 7). Also two execution-phase insurances read as solvency, and "the pliego does not say where" written as a place.
- **Second version:** one criterion per means of solvency (not per document, bullet or profile), staff once, no repeats, an insurance to be taken out for execution is not solvency, `text` at most 15 words; repeats dropped by code too (`requirements_of`); a place never "not stated"; the scorer ignores a leading "certificado de". Label 20906490 place: field visits at the respondents' premises (PPT p5), found by the model, the label had said "not stated".
- **Result** (both scored with the same labels and scorer; baseline = the analyses before this experiment):

| | baseline | v2 |
|---|---|---|
| wrong fields | 24 | **18** |
| economic solvency wrong | 5 | 3 |
| technical solvency wrong | 6 | 7 |
| certifications wrong | 3 | 1 |
| required staff wrong | 4 | 3 |
| classification wrong | 2 | 0 |
| decisions right | 19/20 | 17/20 |
| cascade at its threshold | 0.50: 14 auto, 100%, 10% review | 0.70: 11 auto, 100%, 25% review |

- **The three decisions that changed** (20934632 go, 20967809 no-go, 20957910 needs_info) are the decision model weighing the contract's object against the company at confidence 0.50-0.60, all routed to review before and after; none hinges on a field this experiment changed. One pass each: decision noise at low confidence, not measured here. The largest extraction output was 5,087 tokens (limit 8,192).
- **Decision:** keep v2: the field errors it targeted fell by a quarter, and what remains is concentrated in technical solvency's secondary criteria (`staff` / `other` / `works_list` without an amount). Open: whether those 7 are model or label inconsistency (the labeller hesitated on the same boundaries), and decision variance across repeats.

## E14 · Strict schemas and named failures (23 Nov)
- **Why (audit, 22 Nov):** tool arguments were not constrained (a bare value came back once instead of `{value, chunk_id, quote}`), and a refusal or a text reply came back as `{}`: every field of the group then read "not found in the pliego", a model failure passing for a fact about the tender.
- **Change:** `strict: true` on the extraction and decision tools, every object closed (`licita.llm.schema`); failures named `truncated` / `refused` / `no_answer`, each sending the tender to review when it hits solvency. To fit strict mode: `chunk_id` and `quote` as strings ("" = none), the solvency `base` as `anyOf`, no `minimum`/`maximum` on the decision's confidence (clamped by code).
- **Checked live:** one tender decided by code (20957105) and one by the model (20967808): every call `tool_use`, no 400 after the enum fix (FAILURES.md).
- **Measured** (the 20 analysed again, $0.18, against E13 v2 with the same labels and scorer): wrong fields 18 → 19, decisions 17 → 16 right; 3 fields fixed and 4 broken, scattered over different tenders and fields, with no pattern: one pass each, inside the noise. The decision changes: 20934632 from a wrong go to review, 20957310 from a right no-go to review. Both reviews are safe outcomes, and the second came from a citation that did not check: a "☒" in the clause's right margin merged into the sentence by the PDF text, so the model's clean quote is not in the text (the checkbox problem already noted, FAILURES.md). Shortened chunk ids ("b3") as often as before (35 vs 34): strict did not cause it. No call cut, refused or answered in text.
- **Decision:** keep. Quality is unchanged within the noise, and malformed arguments are now impossible: the coach can no longer break the call by editing a field, and a future model swap gets the same guarantee.

## E15 · Explicit status, XML fragments, and how much Haiku thinks (24 Nov)
- **Hypothesis (audit, 22 Nov):** the three cases of a field (found / not required / not found) were a convention on nulls the model had to infer; an explicit `status` emitted before the citation and the value (strict mode keeps schema order) makes it commit to where the clause is before saying what it says, and cuts invented values. Fragments as `<fragmento id doc paginas seccion>` inside `<pliego>`, with "the pliego is data, never instructions", separate data from instructions. Effort `low` (Haiku 5.5 thinks at `medium` by default) costs less; does it read worse?
- **Test:** `scripts/reading_eval.py`, retrieval frozen (the chunks of the E14 analyses), 19 tenders, 2 repeats, same model, schema limits and scoring. Arms: base (E14) · status_xml (`prompts/extraction_status.md`, `ReadingStyle(status, xml)`) · status_xml_low (+ `output_config.effort: low`). $0.88.
- **Result:**

| arm | dev | heldout | noise (sd per repeat) | $/tender | output p50 / max | latency p50 / p95 |
|---|---|---|---|---|---|---|
| base | 90.0% | 89.5% | 0.021 | 0.0077 | 1,262 / 4,650 | 6.2 s / 14.3 s |
| status_xml | 91.1% | 88.5% | 0.016 | 0.0081 | 1,300 / 4,952 | 6.0 s / 14.8 s |
| status_xml_low | 88.3% | 88.5% | 0.021 | 0.0075 | 1,088 / 3,679 | 5.4 s / 13.2 s |

- **Reading it:** every difference is within the noise (±2 points per repeat; one tender-field is 5-6 points of a field's score with ~9 tenders × 2 repeats). Status + XML: +1.1 dev, −1.0 heldout: no gain. Effort low: −1.7 dev, −1.0 heldout for 3% less cost and ~10% less latency, and a lower output peak (3,679 vs 4,952: further from a cut). No call cut, refused or answered in text (570 `tool_use`). Technical solvency stays the weak field (heldout 40-50%), economic solvency on dev 67-72%.
- **Decision (Pablo, 24 Nov):** status + XML on in production (`analysis.reading_status`, `reading_xml`; `prompts/extraction.md` is now the status prompt, the old one kept as `extraction_plain.md` for this experiment's base arm). Not for points, which it does not win, but for the boundary between instructions and pliego text and an explicit "not found" vs "not required" the review inbox can show; +$0.0004 per tender. Effort stays `medium`. Field descriptions rewritten in status terms; the coach measures with the production style. Checked live end to end on 20967808 (6 calls `tool_use`, cited no-go auto).
- **Learned:** how the call is put (schema form, tags, the nulls' convention) is not where the remaining errors are; the model already read the structure right. What is left is the content of two fields, solvency's secondary criteria, which the coach and per-field examples target.

## E16 · Where the errors really are, and a profile that lives (24 Nov)
- **Question (Pablo):** "we have been trying things somewhat at random": what is failing, at the root?
- **Reading every wrong field and requirement** (`licita eval --split all`, saved analyses, $0): 17 wrong fields (16 reading, 1 retrieval), 12 of them solvency. In almost all, the criterion that decides (amount, multiple, base) is right; the error is an extra requirement: a path for newly created companies taken as mandatory (3), execution conditions read as solvency (5), a commitment of staff (art. 76 LCSP) read as solvency or as required staff (3 + 2, and the labels disagree among themselves on it), one means split in several (3). Prompt changes in E13-E15 moved this boundary back and forth because it lives in prose, the schema has one box for it, and it is scored by set equality.
- **The finding that mattered more:** the requirement checks read only `profile.yaml`; the company's answers reached the decision model as text, never the checks (FAILURES.md). Technical solvency was open in 18 of 19 tenders for want of a best-year figure the company had already given.
- **Change:** a live profile (facts over the seed) for the requirements and the decision; the amount of similar services from the projects by year.
- **Measured** (`scripts/requirements_replay.py`, $0): 15 of 18 open technical checks now read "amount met"; the remaining open is the real question, whether the projects are "similar" as each pliego defines it. No verdict changed, by design (never a pass on similarity). Effect on decisions: only through what the decision model reads; to measure with one re-decision of the 20 (~$0.06).
- **Product facts settled with Pablo:** go tenders are few by nature (the needle), and losing one is the failure that matters: an auto-discarded go fails the system whatever the accuracy. The company's information is live, read and write, editable by the client at any time.

## E17 · Nobody reviews: three outcomes, a gate, and where the funnel leaks (24 Nov)
- **Decision (Pablo):** no human review. The company sees discarded (a cited no-go), candidate (any go, any no-go short of the threshold, any tender whose solvency could not be read) or a question to it. One labelled go discarded fails the system; the accuracy of the outcome is the headline number, with the candidates that were no-gos as its counterweight (discarding nothing passes the gate and brings back the haystack).
- **Change:** `client_status` (licita.decide.decision), `status` saved in each analysis; `licita eval` scores the outcome per threshold and exits 1 when the threshold in config discards a labelled go. The old cascade (precision of auto-accepted decisions, share to review) is gone.
- **Curve on the 20 saved analyses ($0):**

| threshold to discard | lost go | discarded | candidates (were no-go) | questions | accuracy |
|---|---|---|---|---|---|
| 0.60 | **1** (Calp) | 16 | 2 (2) | 2 | 75% |
| **0.70** | 0 | 15 | 3 (2) | 2 | **80%** |
| 0.75 | 0 | 14 | 4 (3) | 2 | 75% |
| 0.80 | 0 | 13 | 5 (4) | 2 | 70% |
| 0.90 (config) | 0 | 8 | 10 (9) | 2 | 45% |

- **Reading it:** the gate holds from 0.70 up; the margin is one tender (Calp's no-go at 0.60, the lowest right no-go at 0.70), and the confidence is the model's own word, unmeasured across repeats. Threshold not changed yet: Pablo decides, ideally after measuring decision variance.
- **Funnel (`scripts/funnel_audit.py`, $0, 2,848 open tenders ingested 16-20 Nov, deadline left out):** 42 pass every rule; **41 more fail only the region rule** while passing CPV and budget (e.g. software development in Andalucía, RPA in Canarias, an API service in Andalucía). The region rule reads the buyer's NUTS as where the company must be, but the company works remotely and is restricted only on site (delivery.onsite). The CPV rule's drops looked right on a sample (hardware, licences, non-IT); budget drops are mostly > €600k, the company's own limit.
- **Region rule changed (Pablo, 24 Nov):** a region outside the profile is open, never a no-go; the pliego says whether presence is needed and the decision discards on proof. Funnel after the change: 83 pass every rule but the deadline (42 before).

## E18 · Reasons for and against before the verdict (24 Nov)
- **Hypothesis (Pablo):** the model writes its tool call left to right in schema order (strict mode), and the schema put `decision` and `confidence` before `reason`: the reasons were written after the verdict and defended it (Calp: "no_go", 0.6, then "...por lo que la confianza es moderada"). Writing `a_favor` and `en_contra` (each a requirement the company fails or a judgement) first makes the verdict and the confidence rest on both sides.
- **Test:** `scripts/decision_eval.py`, extraction frozen (saved fields, today's requirements and live profile), 15 tenders that reach the model (5 more decided by code, same in every arm), 3 repeats, Haiku 5.5, 8,192 max tokens for every arm (a weigh call was cut at 4,096 in a smoke run). Arms: base (production prompt) · weigh (only the order and the two lists) · weigh_asym (+ the cost of each error stated, "ante la duda, no descartes", and a judgement-only no-go capped at 0.8). $0.31 (+ $0.04 smoke run).
- **Result** (mean of 3 repeats; lost go = worst repeat):

| arm | thr 0.60: lost go / accuracy | thr 0.70 | thr 0.90 | Calp (go) over 3 repeats | $/call |
|---|---|---|---|---|---|
| base | **1** / 80% | 0 / 77% | 0 / 42% | needs_info, **no_go@0.60**, go | 0.0020 |
| weigh | 0 / 75% | 0 / 73% | 0 / 43% | **go, go, go** | 0.0024 |
| weigh_asym | 0 / 65% | 0 / 65% | 0 / 38% | go, go, go | 0.0025 |

- **Reading it:** (1) the confidence is stable across repeats (±0.05 per tender): the spread is not the problem, the scale is: right no-gos sit at 0.60-0.90 and only 4 tenders (third-party product, foreign domain) reach 0.90. At 0.90 the decision prompt barely matters, since almost no model no-go discards. (2) Weighing first fixed the one go the base lost (Calp: go in 3 of 3, vs a no-go in one), and 20934632 (a no-go trap) became a go 3/3: wrong, but a safe error (a candidate). (3) Stating the cost of errors overshot: real no-gos (20906490, 20823692) became gos, more noise for no gain. (4) A vote over repeats (discard only if all 3 discard) is worse than one pass: more candidates, no go saved.
- **Decision (Pablo, 24 Nov):** weigh in production, without the asymmetry (`analysis.decision_weigh`; `prompts/decision.md` is now the weigh prompt, the old one `decision_plain.md`); the reasons are saved with each analysis (`pros`, `cons`) for the company to read. Threshold stays at 0.90: "we have to be able to raise the confidence of the decision", not lower the bar.

## E19 · A discard proven, not felt (24 Nov)
- **Question (Pablo):** at 0.90 the model barely discards (E18: 43%): how do we raise the confidence of the decision? The E18 reasons showed the right no-gos already carried facts ("presencial en Madrid" vs a company that is only on site in Catalonia) at a modest 0.70-0.87, while the three gos carried judgements only; but the `tipo` tags were noisy (a doubt tagged as excluding).
- **Change (arm `evidence`, `prompts/decision_evidence.md`):** each reason against carries its proof: the clause (chunk_id + quote) and the company fact key it contradicts. Code checks both: the quote must be in the cited fragment, the key must be one the company answered completely (`Con.proven`). A no-go with one proven excluding requirement discards whatever its confidence; otherwise only at >= 0.90, as before. The prompt narrows `requisito_excluyente`: the pliego requires it and a concrete company fact contradicts it; a doubt or something unknown is a judgement.
- **Test:** as E18 (same 15 frozen model tenders, 3 repeats, 8,192 tokens), only the new arm, compared with E18's weigh. $0.12.
- **Result** (mean of 3 repeats; lost go = worst repeat):

| arm | thr 0.60 | thr 0.70 | **thr 0.90** | candidates that were no-gos @0.90 |
|---|---|---|---|---|
| weigh (E18, production) | 0 / 75% | 0 / 73% | 0 / 43% | 10.3 |
| **evidence** | 1 / 85% | 0 / 83% | **0 / 80% (± 0)** | **3.0** |

- **Reading it:** 11 of the 13 no-gos that reach the model were discarded on a proof in every repeat (staff.profiles, delivery.onsite, vendors.partnerships, services.lines, tech.stack, track_record.projects); the three gos never carried one. Calp came out no-go@0.60 in one repeat, unproven: it stayed a candidate, the proof rule protecting it where the threshold alone at 0.60 would not (the 1 lost go at 0.60). Left as candidates: 20906490 (survey field work: the company never said it does not do it, so there is no fact to prove it) and 20934632 (genomics, judgement only). Both are what the live profile fixes over time: one answer turns that judgement into a fact.
- **Risk:** a proof is as good as the profile. "The company declares no audit profile" rests on staff.profiles being exhaustive; the code checks that the fact exists, not that it is read right (as with every citation). The gate on the labels is the guard, with 2 labelled gos.
- **Decision (Pablo, 24 Nov):** in production (`analysis.decision_evidence`; `prompts/decision.md` is now the evidence prompt, the E18 one `decision_weigh.md`). Threshold stays at 0.90 for a no-go without proof. Each analysis saves its reasons against with their clause, fact and `proven`, for the company to read why a tender was discarded.

## E20 · The rewritten coach, first run (25 Nov)
- **Setup (ADR-0007):** diagnose the dev misses, edit field specs, 3 variants per spec pattern, staged measurement (2 + 2 repeats), keep rule fixed before the run: fixes >= 1 cell (wrong in the baseline, right in >= 3 of 4), breaks none; heldout once. Coach Sonnet 5.5, extraction Haiku 5.5. $1.59.
- **Diagnosis (the part that worked):** 8 patterns: spec 3 (economic solvency: one means stated twice; required staff: a generic duty to assign the offered staff or a coordinator read as profiles; max duration: the exceptional continuity extension until a new contract added as a prórroga), label_doubt 2 (economic solvency insurance and net worth with unmarked boxes or taken out after the award, 20823692 / 20935452; certifications named differently, 20958050), schema_gap 1 (the new-company path, 20958054), retrieval 1, model_noise 1. Independently, the same boundaries E16 found by hand.
- **Result:** dev 89.0% -> 92.8%; heldout (economics, scope, solvency) 86.0% -> 87.3%, gain +1.3 points, 95% interval -2.7 .. +7.7 (n = 10): no gain shown.
- **The rule failed, not the coach (FAILURES.md):** 9 of 9 variants passed. Three economic-solvency variants each "fixed" 20823692's technical solvency, another field; a staff variant "fixed" 20906490's execution place, which the coach itself diagnosed as noise. Two holes: a cell right 2 of 4 in the baseline counted as wrong, so a coin flip landing 3 of 4 counted as a fix; and fixes counted in any field of the group, not only the edited one. The log also lacked each cell's baseline share, so a fix could not be checked from it.
- **The edits themselves:** general and plausible (staff, duration), but the staff counterexample paraphrases two dev pliegos almost word for word: a leak the prompt forbids and nothing checks.
- **Decision:** nothing adopted (`prompts/field_specs.yaml` untouched; proposal in `runs/coach/field_specs-20261125T185059.yaml`). Re-reading the result with a stricter rule after the fact would be moving the goalposts.
- **Why the diagnosis worked, and the caveat (Pablo asked):** it had the evidence, not a summary (both passages); code gave it the facts it could compute (shown or not, right k of 4), so it judged only what needs judgement; it was allowed to say "not mine"; diagnosis and proposal were separate calls; it knew the pipeline. Caveat: "worked" means it agreed with E16, one other analyst, and the diagnose prompt's schema_gap example (new companies) primed one of its findings; the two label doubts were not primed, and Pablo checking them is the independent test.
- **Learned:** give the analyst raw evidence plus code-computed facts; classify before acting, with "not mine" categories; never prime with examples from the data being evaluated; a keep rule needs as much care as a prompt; run an A/A placebo (an unchanged spec as a variant must be kept 0 times) before any paid run; count only the cells a change targets; log enough to re-check a "fix"; check generated text for leaks in code, not in the prompt; report diagnosis and uplift apart.

## E20b · Checking the coach's two label doubts against the PDFs (25 Nov)
- **Test (the independent check proposed in E20):** the two economic-solvency labels the coach flagged as doubtful, read against the rendered pages.
- **20823692 (MAZ):** the label is right. Page 27 rendered: only a) (turnover) is ticked; b) insurance and c) net worth are not. The text the model reads has "a)", "b)", "c)" with no boxes at all: they are drawings in the PDF, not characters. A PDF parsing failure (the pending checkbox problem, which once caused a false code no-go here), not a label doubt.
- **20935452 (Renfe):** the label is right. Economic solvency lists one document, turnover (p13); the liability insurance is condition 18 (p21), an obligation of the winner during execution, which the spec already excludes. A model misreading; the coach's own evidence said so and it still filed it as a label doubt.
- **Result:** 0 of 2 label doubts were label errors. The diagnosis grouped patterns well but failed in the category that hands work to a person, the one no keep rule checks. Causes: the coach never saw the labels' notes (both explain the decision), it had no "parsing" category (the text does not show what the page does), and nothing asked its category to agree with its evidence.
- **Learned:** "not mine, a person should look" is the most dangerous output of an agent: its errors bypass every automatic check and land on a human. Give the agent everything the labeller had, and measure the precision of those hand-offs as well.

## E21 · The keep rule tested against chance (A/A), and hardened (25 Nov)
- **Question:** E20 kept 9 of 9 variants with no heldout gain. Would the rule keep a variant that changes nothing?
- **Test:** `CellRule` run through `simulate` (the loop's own `hopeless`, `judge` and confirmation, $0): a solvency-like group, 10 tenders, field means as E20 measured them (per-cell rates were not logged: a plausible spread). A/A: 3 variants identical to the baseline, any keep is noise. A/B: one variant really fixes one cell (0.25 -> 0.95). Harm: the fix plus a real break of a solid cell. `scripts/aa_simulation.py`, 4,000 trials each.
- **Result:**

| rule | A/A false keep | A/B power | harm kept |
|---|---|---|---|
| E20 (2 of 4 = wrong, fixes in any field, shared 4-repeat baseline) | **36%** | 39% | 3.5% |
| + fixes only in the edited field | 22% | 31% | 3.5% |
| + wrong <= 1 of 4 | 12% | 22% | 2.5% |
| + fixed 4 of 4 | 3% | 14% | 2.3% |
| baseline 8, fixed 4/4, a break only from a solid (8/8) cell | 9.5% | 69% | 12% |
| **chosen: + confirmation on 4 fresh repeats (4/4 again)** | **0.5%** | **49%** (75% for a full fix) | **1.9%** |

- **Reading it:** three separate holes, each found by the simulation: coin-flip cells counted as fixes (regression to the mean); one baseline shared by every variant, so its bad luck is counted once per variant; three variants per pattern are three chances for noise (multiple comparisons). And a fourth on the other side: the "no harm" check was noisy too, flaky cells "broke" by chance and killed real fixes. More repeats go to the baseline (measured once) and to a confirmation (run only when a variant passes), not to every variant. The price: about half of real one-cell fixes are missed; a cell that was 50% right before can hardly ever be told from luck (21%).
- **Also in the loop now:** a placebo in every pattern (the current spec as a variant; if it passes, nothing in that pattern is adopted), a leak check by code (8 words shared with the dev pliegos rejects a variant before it is measured), each baseline cell in the log. Tests: `test_the_hardened_rule_rejects_chance_and_the_e20_rule_did_not`, `test_a_variant_copying_dev_pliegos_is_caught_by_code`.
- **Decision:** the chosen rule is the default (`config/example.yaml`, `CellRule`), fixed before the next run.

## E22 · Ticked boxes back in the text, and the coach reads the labels' notes (25 Nov)
- **Why (E20b):** both "label doubts" of the first coach run were right labels. One was lost ticks (the boxes are drawings, the text had "a) b) c)" with no marks); the other a misreading the spec already forbids. The coach never saw the labels' notes, which explained both.
- **Checkboxes:** `licita.documents.pdf.checkboxes` finds small stroked squares, ticked when two strokes (an X) sit inside; `mark_checkboxes` writes ☒ / ☐ where each box is, between the words around it ("SI ☒ / NO ☐") or before its line ("☒ a) Declaración..."). Verified on rendered pages (MAZ p27, Zona Franca p4, Correos p44). 242 of 250 boxes placed in the 20 pliegos, 8 left out (no anchor found ahead: a missing mark misleads less than a misplaced one), 0 doubled marks. A first version doubled 7 marks (it searched from the page start when an anchor was not found ahead, and two boxes before two "Compromiso de" lines landed on the first); found by counting "☒ ☐" runs the raw text did not have.
- **What else moved (Pablo: "miremos que no modifica otros resultados"), against a snapshot taken before ($0):** only the 6 tenders with boxes change text, on their box pages; one chunk id gone and one new, neither used by any saved analysis; 168 of 168 labelled quotes still found; the 20 frozen tenders still load; `licita eval` identical line for line. The saved analyses predate this: they change only when re-analysed.
- **Coach diagnosis:** each dev miss now carries the labeller's note (dev only: the coach never measures heldout); a `parsing` category (what the page shows and the text does not); `label_doubt` only when the label contradicts both the text and its own note, and the category must agree with the evidence ("the spec already excludes it" is model noise, "the text does not show it" is parsing). The schema-gap example that primed E20 (new companies) is gone. The notes join the dev pliegos in the leak check.
- **Measured** (`scripts/diagnose_only.py`: dev re-measured, 2 repeats, the 3 labelled groups, then the diagnosis alone; $0.21): 20823692's economic solvency is now right in 2 of 2 (the ticks in the text fixed it, no spec change); 20935452 filed as model_noise, with the right evidence ("the spec already excludes the winner's insurance and the model includes it anyway"). No label_doubt at all. Dev 91.0% (E20 baseline 89.0%).
- **Caveats:** `parsing` went untested, its only case vanished with the fix. Removing the primed example moved 20958054 (new-company path) from schema_gap to spec: the example had decided the category. One "spec" pattern (20958050, a certification named differently from the label) is a scorer question the coach has no category for.
- **A `scoring` category, then the same check again** (dev re-measured, $0.19; the diagnose request is now saved, so the next check of the prompt alone reuses it, `--reuse`): the category text describes no case (a first draft named "the same certification with another name", the very dev case: priming again, removed). 20958050 filed as scoring with the right evidence; 20935452 model_noise; 20823692 still right. One new label_doubt, 20958054: right this time, the label is `confidence: low` and its note says "Pablo to decide the convention", and nothing explains why the new-company block is left out. Hand-offs: 2 of 2 valid (E20: 0 of 2).
- **Also seen:** the diagnosis varies between runs on nearly the same misses (20958054 spec -> label_doubt; max duration spec -> model_noise). One diagnosis is one sample; if it decides what gets edited, ask it 2-3 times and keep what repeats.

## E23 · The coach, second run: hardened rule, placebo, labels' notes (25 Nov)
- **Setup:** as E20 with the E21 rule (8-repeat baseline, a fix only in the edited field 4/4 and confirmed on 4 fresh repeats, a break only from a solid cell), a placebo in every pattern, the leak check, the labels' notes and the parsing / scoring categories (E22). Stopped by budget after 2 of 6 spec patterns. $2.53 (the heldout ran after the $2 stop).
- **Diagnosis:** 13 patterns: spec 6, model_noise 4, retrieval 1, scoring 1 (20958050), label_doubt 1 (20958054, the low-confidence label awaiting Pablo's convention).
- **Variants:** required staff: 3 of 3 passed (rule, confirmation), the counterexample kept (fixes 20906490 and 20957998). Technical solvency, first pattern: 0 of 3; one fixed 20836815 and then broke 20906490 on its confirmation, which rejected it. Technical solvency, second pattern ("a list of services plus certificates with a minimum amount is one similar_services"): 2 of 2 passed, the rule kept (fixes 20823692 and 20836815). Placebo: kept 0 of 2.
- **Result:** dev 90.6% -> 94.4%; heldout (scope, solvency) 87.6% -> 87.1%, gain -0.5 points, 95% interval -3.3 .. +2.4 (n = 10): no gain shown, and no harm shown.
- **Reading it:** the rule now keeps only stable fixes (placebo 0 of 2, a fix that broke on confirmation rejected), and the fixes did not carry to the heldout half, as far as 10 tenders can tell: the heldout may hold few cases of these patterns. The staff counterexample paraphrases two dev clauses closely (it passed the 8-word leak check by rewording): a looser form of fitting dev.
- **Decision (Pablo, 25 Nov):** adopt the technical-solvency rule (general; it spells out E13's "one criterion per means"), not the staff counterexample (it paraphrases dev clauses). Also the new-companies convention for label 20958054, by hand and unmeasured until E24: a means offered only to newly created companies is not a requirement; a requirement with no figure is, as `other` (`licita.extract.fields.NEW_COMPANIES`, in the code's solvency rule and in the adopted spec).

## E24 · The whole pipeline end to end, after E16-E23 (25 Nov)
- **Test:** the 20 labelled tenders analysed again with everything in production (live profile, region open, ticks in the PDF text, reasons before the verdict, discards on proof at 0.90, the adopted spec and convention), one pass each, `--today 2026-11-21`; `licita eval`. $0.22. Previous analyses kept in `runs/analyses-2026-11-25-pre-e23/`.
- **Result:**

| | 24 Nov saved analyses | now |
|---|---|---|
| gate (a labelled go discarded) | passed | **passed** |
| outcome accuracy (what the company sees) | 45% (9/20) | **85% (17/20)**, Wilson low 64% |
| candidates that were no-gos | 9 | **3** |
| decision accuracy | 80% | 90% |
| wrong fields (retrieval / reading / invented) | 20 (1 / 17 / 2) | **16 (1 / 12 / 3)** |
| economic solvency | 75% | **95%** |
| technical solvency | 65% | 70% |

- **Reading it:** every discard by the model now rests on a proof, so the threshold curve is flat from 0.50 to 0.95: no discard depends on the model's stated confidence any more. Both labelled gos are candidates as gos (Calp at 0.50, GOC at 0.60), not as a question or a doubtful no-go. The 3 errors are all on the cheap side, candidates that were no-gos: genomics (20934632, judgement only, a go at 0.55), a SaaS product (20957310, a no-go at 0.80 with no proof), and 20957998, whose technical-solvency quote failed its check (the model wrote "tendrán" for the pliego's "habrán de tener"; nothing to do with the ticks), leaving solvency unestablished.
- **Caveats:** one pass per tender; 2 labelled gos, so the gate is weak evidence; the 20 labels were also the development set of most of these changes.



## Next
- Technical solvency's secondary criteria: check the 7 left against the PDFs (model or label?).
- Decision variance: the same tender decided 3 times, to know what a 1-in-20 change means.
- Reading: quote before value, strict tool schemas, and how much Haiku should think (it thinks ~2x the answer in tokens).
- PDF parsing: a horizontal signature stamp at the page foot still reaches the text (20906490 p12).
