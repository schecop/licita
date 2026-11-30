# Failures

Every real failure, newest first: symptom, how it was found (trace, eval, test), root cause class, fix, and the regression test or eval case added.

**Classes:** ingestion · PDF parsing · retrieval · extraction · rules · model · labels · front

**Summary by class:** ingestion 4 · rules 9 · PDF parsing 4 · extraction 8 · model 5 · labels 2 · front 4

<!-- Template:
## YYYY-MM-DD · <short title>
- **Symptom:**
- **Found by:** trace / eval / test / manual run
- **Root cause (class):**
- **Fix:**
- **Regression test / eval case:**
-->

## 2026-11-27 · A PDF that fails to load takes the whole tender page down
- **Symptom:** in the video's automated captures (Playwright's bundled Chromium 131), `/app/t/<n>` showed the full-page «Algo ha fallado al cargar la página» instead of the tender: the analysis, which does not need the PDF, was lost with it.
- **Found by:** manual run of `video/capture/capture.ts` (console: `UnknownErrorException` in react-pdf's `<Document>`, caught by React Router's error boundary).
- **Root cause (front):** react-pdf 11 (pdf.js 5) needs a newer browser engine than Chromium 131, and the PDF viewer has no error boundary of its own, so its render error climbs to the route's boundary. In current Chrome it works, which is why the browser checks never saw it.
- **Fix:** captures run on the installed Chrome (`channel: 'chrome'`). In the product, `PdfBoundary` (`web/src/components/PdfViewer.tsx`) wraps the document only: a render error stays in the PDF pane, which shows «No se ha podido mostrar el pliego» with «Descargar el pliego» and «Reintentar»; the toolbar and the analysis beside it keep working; it resets when another document is picked. Checked on the failing browser itself (Playwright's Chromium 131 on `/app/t/20913966`: no route error screen, analysis shown, fallback shown) and on current Chrome (the cited page still opens, p. 20 highlighted).
- **Regression test / eval case:** `web/src/test/pdf.test.tsx`: react-pdf's `<Document>` mocked to throw; the analysis next to it stays, the fallback and the download link show.

## 2026-11-26 · Every certification check cited the first certification's clause, code no-gos included
- **Symptom:** in 20958050 the check "Red Nacional de SOC (RNS) … nivel PLATA" (open) cited the ENS sentence ("Certificación de conformidad con el Esquema Nacional de Seguridad…"), not the RNS one. Worse, 20958054 was **discarded by code** on six failed certifications (ISO 45001, ISO 14001, IEC 62443-3-3/-4-1/-4-2, ISO/IEC 33000), each citing the ENS sentence: a no-go whose quote does not contain what it says the company fails, against rule 1. Same pattern in 20957685, 20957310, 20571167 (5 of the 20 analyses).
- **Found by:** a Claude session answering a consultant's question through the new MCP server (`get_tender`): it compared the requirement's citation with the decision's and saw they disagreed.
- **Root cause (rules):** `certifications` is a list field with one citation for the whole field (the quote of its first item), and `check_requirements` gives every per-certification requirement that same `certs.citation`. The decisions held (the model cites its own clauses; 20958054's certifications are all mandatory, the "o" before each is Word's second-level bullet, as the label says), so no eval number moved; only the citation a reader checks was wrong.
- **Fix ($0, code only):** `cert_citation` (`licita.decide.requirements`) gives each certification its own quote: the line of the cited chunk that names it (its identifier, `62443-3-3` told from `62443-4-1`; ENS by name; otherwise most of its words), preferring a line that asks for it, with that line's page. A bare list item ("o  ISO 45001.") is quoted under the bullet that asks for the list ("▪ Certificaciones en vigor … … o ISO 45001."), an ellipsis quote that `quote_in` checks. Only the cited chunk is searched, not the whole pliego, where a certification also appears in award criteria. No line found: no citation, and a `fail` becomes `open` (a no-go never discards without the clause that names it). The graph passes its chunks; `scripts/requirements_replay.py` rebuilds them from the pliegos, flags any certification quote that does not name its certification, and with `--write` rewrites only analyses whose verdicts did not move. Result on the 20: verdicts unchanged (fail 8, open 23, pass 24), quotes not naming their certification 12 → 0, 18 citations rewritten, `licita eval --split all` identical (gate passed, 85%, 3 false candidates). Backup: `runs/analyses-2026-11-26-pre-cert-cites/`. Two things the right quote now shows: in 20571167 ISO/IEC 27001 is a framework the experience must cover, not a required certification (an extraction misread, harmless: pass); in 20957310 ISO 9001 is not in the cited block (pass, now uncited).
- **Regression test / eval case:** `tests/test_cert_citations.py` (own line and page per certification, list item under its bullet, 62443 parts told apart, an unfound clause cannot discard, field quote as fallback); `test_a_certification_the_company_lacks_is_a_plain_fail` and `test_ens_is_compared_by_category` (tests/test_citations.py) rewritten to cite a clause that names the certifications, since they used the failure's own pattern; the replay's BAD check over the saved analyses.
- **Follow-up (27 Nov), the fix's own quote misled:** the RNS citation now began "o  Certificación de que el Centro …", and a second session through the MCP read the "o" as "or" (an alternative to the ENS, which would drop the requirement). PCAP p. 8 says otherwise: "• … disponen de las siguientes certificaciones: o ENS … o RNS …", the "o" being Word's second-level bullet, so both are required. Now a list marker is stripped from the quote, and an item marked "o" (or one that does not itself ask) is quoted under the line that introduces its list ("Las empresas licitadoras deberán acreditar también, que disponen de las siguientes certificaciones … Certificación de que el Centro …"). 12 citations rewritten, verdicts and eval unchanged. Test: `test_an_o_bulleted_item_is_quoted_with_its_list_so_it_never_reads_as_or`.

## 2026-11-26 · The web asked the company four questions no tender was waiting for
- **Symptom:** «Preguntas» showed 4 open questions (staff profiles, tech stack, projects, on-site work) on topics the profile showed as complete, while the inbox counted 0 questions; three screens contradicted each other.
- **Found by:** the UI/UX review agent (Opus), walking the three variants.
- **Root cause (front):** questions 9-12 were opened by analyses on 22-23 Nov; every tender has been re-analysed since (E24) and none asks any more, but a question stays open in the store until answered, and the API listed every open one. The front counted rows with `needs_info` in some places and questions in others.
- **Fix:** the API lists a question only while some tender's current analysis still needs that fact (with the tenders waiting and whether the topic is already known); every screen reads `/api/questions`. Re-asking a known topic for a detail more stays (22 Nov design). Store untouched.
- **Regression test / eval case:** `test_only_questions_a_current_analysis_waits_on_are_listed` (tests/test_api.py).

## 2026-11-25 · The search job hung its own test, and could hang a client
- **Symptom:** the API test of «Búscame licitaciones» never finished (moved to the background after 120 s): the SSE stream waited for events that never came.
- **Found by:** test (tests/test_api.py), the first run.
- **Root cause (front):** without `with TestClient(app)`, each request runs on its own event loop, so the job's asyncio task died with the request that started it; `Jobs.follow` waited on `status == "running"` forever. The same could happen in production to a job whose task dies without writing `error` (a server restart mid-run).
- **Fix:** the test client opens one loop for the whole test (as a server has); `follow` stops when the job's task is done or missing, not only on a status flag; a job read back from disk with no `done`/`error` is `lost`, not `running`.
- **Regression test / eval case:** `test_the_search_job_runs_in_the_background_and_its_log_resumes` (tests/test_api.py).

## 2026-11-25 · The new front did not build: index.html written as cp1252
- **Symptom:** `vite build` failed with "Could not load index.html - stream did not contain valid UTF-8".
- **Found by:** `npm run build`.
- **Root cause (front):** a Python one-off edited `index.html` with `Path.write_text` and no encoding; on this Windows box the default is cp1252, so «públicas» was written in a legacy encoding.
- **Fix:** converted with `iconv` to UTF-8; every scripted edit passes `encoding="utf-8"` (noted in Claude's memory with the heredoc rule).
- **Regression test / eval case:** CI's web job builds the front (`npm run build`), now with `npm run lint` and `npm test`.

## 2026-11-25 · The coach's keep rule counted coin flips as fixes
- **Symptom:** the first run of the rewritten coach kept 9 of 9 variants, while the heldout showed no gain (+1.3 points, interval -2.7 .. +7.7).
- **Found by:** reading which cells each variant "fixed": three economic-solvency variants all fixed the same technical-solvency cell (another field); a required-staff variant fixed an execution-place cell the coach had diagnosed as noise.
- **Root cause (evals):** `CellRule` counted a cell right 2 of 4 times in the baseline as wrong (`wrong_at = 0.5`), so a flaky cell landing 3 of 4 after any change was a "fix" (regression to the mean); and it counted fixes in every field of the re-extracted group, not only the edited field. Written by Claude on 24 Nov, approved before the run; the unit tests checked the arithmetic, not the statistics.
- **Fix (25 Nov, E21):** the rule tested against chance first: an A/A simulation through the loop's own code put the E20 rule at 36% false keeps. Hardened: a fix only in the edited field, wrong = <= 3 of 8 on an 8-repeat baseline, fixed = 4 of 4 and again on 4 fresh repeats, a break only from a solid cell; 0.5% false keeps, ~50% power. Plus a placebo variant in every pattern of a real run, a leak check, and each baseline cell logged.
- **Regression test / eval case:** `test_the_hardened_rule_rejects_chance_and_the_e20_rule_did_not`, `test_a_variant_copying_dev_pliegos_is_caught_by_code` (tests/test_coach_specs.py); `scripts/aa_simulation.py`.

## 2026-11-24 · The region rule threw away remote IT work before anyone read it
- **Symptom:** 41 open IT tenders in 5 days (16-20 Nov) passed CPV and budget and were dropped only because the feed's place of execution was outside the profile's regions: software development in Andalucía, RPA in Canarias, an API service in Andalucía. As many as passed every rule (42).
- **Found by:** `scripts/funnel_audit.py`, asking where the rules can lose a go: every labelled tender had passed the rules, so no eval could see one they dropped.
- **Root cause (rules):** the rule read the feed's NUTS code as where the company must be. It is usually the buyer's location; the company works remotely and is limited only on site (delivery.onsite: Barcelona, Girona, Tarragona, never full time).
- **Fix:** a region outside the profile is "open", never a fail: the tender goes on to its pliegos, and a presence the company cannot cover is a proven excluding requirement in the decision (execution_place vs delivery.onsite, E19). ~8 more tenders a day through the pipeline (~$0.07/day).
- **Regression test / eval case:** `test_cantabria_fails_on_budget_and_its_region_is_left_to_the_pliego` (tests/test_rules.py), tests/test_cli.py.

## 2026-11-24 · The rules never read what the company had answered
- **Symptom:** technical solvency was "open" in 18 of 19 analysed tenders ("company's 3-year total €900,000, one year?"), although the company had listed its projects with year and amount on 22 Nov (best year 2025: €520,000, above every amount asked in the 20 tenders).
- **Found by:** reading every wrong field and every requirement verdict of the saved analyses with Pablo, asking why the decision so often ended at low confidence.
- **Root cause (rules):** two company profiles that did not talk: `profile.yaml` (static), read by the requirement checks, and the learned facts (ADR-0004), read only by the decision model as prompt text. Answers improved the model's context and never the checks done by code.
- **Fix:** `licita.profile.live_profile`: the current facts over the YAML seed, read by the requirements and the decision. New fact key `finance.solvency` (turnover, net worth, insurance, staff, certifications, ENS, classification), seeded once from the YAML, then editable like any fact. Similar services: the amount from the projects summed by year, "met" only when the best year reaches it (true under the best-year and the 3-year-total readings), a code fail only when even the total of a complete list falls short; never a pass, since whether those projects are "similar" is the pliego's definition. `scripts/requirements_replay.py` replays the checks over saved analyses ($0): 15 of 18 open checks now say "amount met"; no verdict changed, by design.
- **Regression test / eval case:** tests/test_live_profile.py.

## 2026-11-23 · Strict tool use rejected a nullable enum (HTTP 400)
- **Symptom:** the first live extraction with `strict: true` failed: "Enum value 'annual_value' does not match declared type ['string', 'null']".
- **Found by:** one live tender analysed on purpose before any batch (the unit tests passed: they cannot compile a grammar).
- **Root cause (extraction):** the solvency `base` was a type list with an enum holding `None`; the strict compiler takes an enum under one type only. The other limit it would have hit: 19 union-typed parameters in the solvency group, cap 16.
- **Fix:** `base` as `anyOf` [string enum, null]; `chunk_id` and `quote` plain strings ("" = no citation): 19 → 11 unions.
- **Regression test / eval case:** tests/test_strict_schemas.py: every tool schema closed, ≤16 unions, no unsupported keywords, no enum under a type list.

## 2026-11-23 · A richer solvency schema cut 6 of 20 extractions at max_tokens
- **Symptom:** after solvency became nested requirements with a `text` per criterion, decisions fell from 95% to 60%: 6 tenders ended in review "solvency not established (truncated)".
- **Found by:** `licita eval` after re-analysing the 20 labelled tenders (docs/experiments.md, E13); `stop: max_tokens` in the saved calls.
- **Root cause (extraction):** Haiku 5.5 thinks before the tool call and that thinking counts as output but is not kept: ~1,100 output tokens for ~760 characters of answer even before. The nested schema raised the solvency call from at most ~2,950 to over 4,096 (`extraction_max_tokens`). The `truncated` check worked as built: a cut answer is never used.
- **Fix:** `extraction_max_tokens` 4,096 → 8,192 (output is $0.50/Mtok); the six re-analysed peaked at 5,004. Watch the largest output per schema change, not only the average.
- **Regression test / eval case:** `test_an_extraction_cut_at_max_tokens_is_truncated_not_not_found` (tests/test_graph.py) already covers the detection; the eval run is the case.

## 2026-11-23 · A gold label older than what we learned about the company
- **Symptom:** Zona Franca (20836815) labelled go; the model said no-go, "the pliego binds the bidder to 7 profiles and the company can put at most 6 people on one contract".
- **Found by:** reviewing the decisions still wrong after the retrieval changes (docs/experiments.md, E11); Pablo checked the 7 profiles in the PCAP.
- **Root cause (labels):** the label was made on 22 Nov before the company answered "A un mismo contrato podemos dedicar 6" (fact `staff.profiles.max_people_per_contract`, from the simulated company). Labels are judged against what Licita knows about the company, so a label can go stale when a fact arrives.
- **Fix:** label changed to no_go (Pablo, 23 Nov), deciding clause PCAP p9 (the commitment to assign the listed staff), the reason in its notes.
- **Regression test / eval case:** 20836815; when a fact changes, the labels whose notes depend on it should be re-read (not automated yet).

## 2026-11-23 · A vertical signature stamp interleaved into the clauses' text
- **Symptom:** 20906490 went to review by code, "solvency not established: economic_solvency (bad_quote)", although the model read the amount right (214,800 €).
- **Found by:** printing the block's text around the amount: "...referido al mejor ejercicio dentro de      esta de      los tres últimos disponibles importe igual o superior a 214.800,00 €. Se 2026-11-12". The model quoted the clean sentence, which was not in the polluted text.
- **Root cause (PDF parsing):** the e-signature stamp printed vertically in the left margin ("FIRMADO", signer with date and time, "Puede comprobar la autenticidad de esta copia mediante CSV: ..."; PyMuPDF line direction (0, -1), x 1-22 pt on a 595 pt page). Sorted reading order merges its words into the body's lines; the repeated-line filter only caught it when it fell on lines of its own. 421 of 1,616 pages in 14 of the labelled documents carried it.
- **Fix:** `read_pdf` reads each page clipped to its body: rotated text inside a band of 12% of the width at the left or right edge is left out; rotated text in the body (a table's vertical header) is kept. Every labelled quote still matches the cleaned text.
- **Regression test / eval case:** `tests/test_documents.py::test_a_vertical_margin_stamp_is_left_out_but_rotated_body_text_is_kept` (a synthetic PDF with a margin stamp and a rotated body header); 20906490 economic solvency.

## 2026-11-23 · Block ids shortened by the model: right values, every citation unknown
- **Symptom:** in the small-to-big comparison (`scripts/blocks_extraction_eval.py`) extraction over parent blocks scored 68% dev and 39% heldout against 81% / 86% over chunks; `estimated_value_eur` 10% on heldout.
- **Found by:** one heldout tender (20957105) extracted again with every field's check printed: the values were right (110,050 €, 1,226,050 €), the checks `unknown_chunk`. The model cited `"b8"` for `"PPT:b8"`.
- **Root cause (extraction):** block ids (`<doc>:b<n>`) read like a document prefix plus the "real" id, and the model dropped the prefix; chunk ids (`PCAP:p6:1`) do not invite it. An unknown id voids the value, so a citation-format slip looked like a reading failure.
- **Fix:** `check_field` resolves a shortened id when exactly one chunk's id ends with it and its text holds the quote; the quote is still checked by code (ADR-0001), and an ambiguous or unmatched id stays `unknown_chunk`. The comparison is re-run after the fix.
- **Regression test / eval case:** `tests/test_citations.py::test_a_shortened_chunk_id_resolves_only_when_one_chunk_holds_the_quote`.

## 2026-11-22 · The prompt cache missed: each field group sends a different tool
- **Symptom:** the whole-pliego experiment (`scripts/full_context_eval.py`) cost $0.54, not the $0.33 planned: cache reads equalled cache writes (2.79M each), when one write per tender should feed four reads.
- **Found by:** the run's own cache counters (`usage.cache_read_input_tokens` per call, summed per arm).
- **Root cause (model):** the cache is a prefix in the order tools → system → messages, and each field group defines its own `record_fields` schema, so the five groups never share a prefix. The only reads were repeat 2 reusing repeat 1's cache for the same group. The breakpoint on the pliego was right; the tools before it differed.
- **Fix:** documented on `extract_group` (`cache` needs the same tool list in every call: send all groups' tools, or one schema). Not built: the experiment showed whole-pliego extraction is not better than RAG (81.1% vs 83.9% on 9 tenders), so the path was not adopted.
- **Regression test / eval case:** the experiment prints cache read/write per arm; a shared-context run whose reads are not ~(groups - 1) x its writes is this bug.

## 2026-11-22 · A false no-go by code on a box nobody ticked
- **Symptom:** MAZ (20823692) got an automatic no-go: "insurance €609,565 (1 x estimated_value): company €600,000 [fail]". The pliego's Anexo IV lists three economic solvency means with boxes; only a) turnover is ticked (rendered p27). The decision (no-go) happens to be right, for other reasons (a health-degree consultant, healthcare track record).
- **Found by:** labelling the 11 new tenders; rendering the page.
- **Root cause (PDF parsing → rules):** the same lost ticks as Zona Franca, now with a consequence: extraction read all three listed means as cumulative requirements and code failed the company on one that is not asked. The costliest error class (a false no-go by code), masked here by a correct final decision.
- **Fix (25 Nov, E22):** ticked and unticked boxes are detected among the page's drawings and written into the text as ☒ / ☐ where each box is: p27 now reads "☒ a) Declaración sobre el volumen...", "☐ b) Póliza de seguro...", "☐ c) Declaración del Patrimonio neto...". Takes effect when the tender is analysed again.
- **Regression test / eval case:** 20823692, field `economic_solvency` (gold: turnover only); the label's notes say code no-gos on it must not count as precise.

## 2026-11-22 · "Solvency not established" blocks tenders that ask no solvency
- **Symptom:** Calp (20967809), a correct go, went to review by code: "solvency not established: economic_solvency (not_found)". Six of the 20 tenders end at this check without reaching the decision model.
- **Found by:** labelling; the eval's "by requirements" rows.
- **Root cause (rules):** in an "abierto simplificado abreviado" (art. 159.6 LCSP) the pliego asks no solvency and says nothing about it; "not found" is the right reading, but the rule treats it as unreadable. In the other five the solvency exists and extraction missed or misquoted it (bad_quote, unknown_chunk): an extraction problem, for the coach.
- **Fix:** pending: let the procedure type (159.6, or an explicit waiver) make "not found" mean "none required"; keep review only when the pliego states solvency and extraction could not cite it.
- **Regression test / eval case:** 20967809 (gold go, solvency absent).

## 2026-11-22 · The budget rule reads the budget, not the valor estimado
- **Symptom:** Ineco (20957105, VE 1,226,050 with 24 months of extensions) and RTPA (20958050, VE 730,120) passed the profile's 600k ceiling because their budgets are 110k and 122k.
- **Found by:** labelling.
- **Root cause (rules):** the profile's `budget_eur` range was written as "contract value the company can take on", but the rule compares it with the budget. Which one a company means is a profile question.
- **Fix:** pending (Pablo): compare the VE, or make the profile state which. Not urgent: both were no-go for other reasons.
- **Regression test / eval case:** 20957105, 20958050.

## 2026-11-22 · The PCAP downloaded was a blank template; the real data is a separate annex
- **Symptom:** Sanidad (20934632): solvency, budget and duration "not found". The PCAP is the Generalitat's "pliego tipo" whose Anexo I reads "Cifra: … €"; the filled Anexo I is another document on the PLACSP page.
- **Found by:** labelling (the template text).
- **Root cause (ingestion):** the feed's `legal` link points at the template; the filled annex is an `additional` document, which nobody downloaded.
- **Fix:** downloaded ANEXO_I.pdf for this tender (22 Nov). For the pipeline: download `additional` documents too when the PCAP looks like a template (unfilled placeholders), or always, deduplicated.
- **Regression test / eval case:** 20934632 (labels cite ANEXO_I).

## 2026-11-22 · esPublico's side stamp breaks sentences in the extracted text
- **Symptom:** four labelled quotes from two esPublico pliegos (Alicante, Calp) were found in no chunk: "...que se deba gestiona acudir in situ espublico", "...por otros 2 4 años más... página| gestiona".
- **Found by:** `licita eval` (unlocatable quotes), then matching word by word against the chunks.
- **Root cause (PDF parsing):** the vertical signature stamp on every page is extracted as words interleaved with the body lines; the repeated-line filter does not catch fragments inside a line. Table values also land in the next chunk.
- **Fix:** the four quotes shortened to the intact part. For the pipeline: drop the stamp's words by position (the stamp is a rotated text block at the page margin).
- **Regression test / eval case:** 20935313, 20967809 (labels).

## 2026-11-22 · A cut reading of a company answer was charged to the company
- **Symptom:** answering the track-record question with six projects, Licita asked back for "los proyectos de los últimos tres años" as if nothing had been said.
- **Found by:** first real answer through `licita answer` (the simulated company).
- **Root cause (model):** the reading call had `max_tokens=1024` and six projects took 831-1,024+; the cut reading came back as `{}`, was stored as the company's turn with everything missing, and spent one of its three follow-ups.
- **Fix:** a failed reading (cut, no tool call, broken arguments) raises `ReadingFailed` before anything is stored: no turn, no follow-up spent, the question stays as it was, and the CLI says it was Licita's failure. Cap raised to 4,096. The two bogus turns were removed from the local database; the same answer then got a follow-up for exactly the one amount missing.
- **Regression test / eval case:** `test_a_failed_reading_stores_nothing_and_spends_no_follow_up` (cut and no tool call), `test_a_reading_with_nothing_stated_is_a_follow_up` (tests/test_answers.py).

## 2026-11-22 · The decision cannot see an on-site requirement: no field holds it
- **Symptom:** San Fulgencio (desktop support) needs someone on site within half an hour of a call and visits every 1-3 working days (PCAP p1-2). With `needs_info` available, the real model asked only for the company's track record, never for where it can work on site.
- **Found by:** the first real run of `needs_info` on the 4 tenders where labelling had to guess.
- **Root cause (extraction):** the decision reads the extracted fields and their cited chunks only. No field asks for the place of execution or presence required, so the clause never reaches the decision. Labelling found the same clause decisive in two tenders (San Fulgencio, Policía: full time on the Police premises in Madrid).
- **Fix:** `execution_place` in the `scope` group (Pablo, 22 Nov), labelled on the 9. After the company answered, San Fulgencio and Funerarias became correct no-gos; Policía is still a wrong go (0.50, to review) because the field picked a generic clause from the PCAP instead of PPT p20: an extraction error, for the coach.
- **Regression test / eval case:** 20957352 (gold no-go, deciding clause PCAP p2), 20913966.

## 2026-11-22 · A decision cut at max_tokens by its own reasoning
- **Symptom:** Funerarias de Madrid: "the decision was cut at max_tokens"; the call used all 2,048 output tokens (5,584 in).
- **Found by:** first real run with the company knowledge in the decision request.
- **Root cause (model):** the prompt did not bound `reason`; with more to weigh (facts, catalogue, needs_info) the model wrote a page of reasoning before calling the tool.
- **Fix:** `reason` at most three sentences in `prompts/decision.md`; `decision_max_tokens` 2,048 → 4,096 (a cut call is still reported, never guessed). Re-run: a decision with three `needs_info` keys, in 6 calls, $0.0066.
- **Regression test / eval case:** `test_a_decision_cut_at_max_tokens_goes_to_review` (unchanged); 20571167 in the eval set.

## 2026-11-22 · A field sent as a bare value crashed the graph
- **Symptom:** `licita analyse 20913966` died in `extract` with `AttributeError: 'str' object has no attribute 'get'`.
- **Found by:** real run (the same tender extracted fine on 20 Nov: the model's output varies).
- **Root cause (extraction):** the model sent one field as a bare string instead of `{value, chunk_id, quote}`; `check_field` assumed an object.
- **Fix:** a bare value is a value with no citation: `uncited`, so the tender goes to review like any uncited field.
- **Regression test / eval case:** `test_a_bare_value_instead_of_an_object_is_uncited_not_a_crash` (tests/test_citations.py).

## 2026-11-22 · Ticked boxes are lost in the PDF text
- **Symptom:** Zona Franca's PCAP reads "Acreditación de la solvencia ... mediante clasificación: SI / NO" in the extracted text; the rendered page shows NO ticked. The model reported classification `not_found`.
- **Found by:** labelling (rendering the page as an image to check).
- **Root cause (PDF parsing):** the boxes are drawn shapes, not characters; PyMuPDF's text has no trace of which one is ticked. Some pliegos use ☒/☐ characters (Correos), which survive.
- **Fix (25 Nov, E22):** `licita.documents.pdf.mark_checkboxes`: the drawn boxes are found (a small stroked square; ticked when an X is inside) and written as ☒ / ☐ between the words around them ("SI ☒ / NO ☐"). 242 of 250 boxes in the 20 pliegos placed, 8 left out rather than misplaced; the text of pages without boxes is unchanged (snapshot check).
- **Regression test / eval case:** 20836815, field `classification` (gold: waived, PCAP p8); tests/test_checkboxes.py.

## 2026-11-22 · The labels drafted by the model were wrong in half the fields
- **Symptom:** labelling 9 tenders from the model's drafts, 52% of fields had to be corrected: a second solvency criterion missed, a staff profile missed, certifications dropped from a list of nine, the client's own Director Técnico listed as a profile to supply, a coordinator invented.
- **Found by:** labelling independently from the PDFs (not from the draft), then comparing.
- **Root cause (labels):** a draft anchors the labeller; confirming it field by field would have hidden the model's errors in the gold.
- **Fix:** labels read from the PDFs first, the draft compared after; `checked: confirmed/corrected` measures how much was changed (48 / 52%). Labelled by Claude with confidence per field; Pablo checks every decision, every low-confidence field and a sample (`checked_by`).
- **Regression test / eval case:** `licita eval` reports "fields confirmed as drafted"; a value near 100% is a warning sign.

## 2026-11-20 · Solvency schema assumed a fixed amount: half the tenders to review
- **Symptom:** after the max_tokens fix, 5 of 9 tenders still went to review with "solvency not established" (turnover and similar services `not_found`).
- **Found by:** the saved analyses (`runs/analyses/`): in all 5, retrieval had the solvency clause in the top 8, the call was not cut, and the model answered null, correctly. The pliegos said "≥ the valor estimado", "1,5 times the annual value", "a positive net worth", "an insurance of 75.000 €", or a list of works with no amount.
- **Root cause (extraction):** the schema had two euro amounts, written from the synthetic pliego; any other form of solvency had nowhere to go, and "no number" was read as "not established". Also, one model copied the chunk id with its brackets ("[CUADRO:p6:1]").
- **Fix:** ADR-0003: solvency as the pliego states it (criteria with kind, fixed or relative amount, any_of), relative amounts computed by code from the feed and `max_duration_months`, insurance and net worth compared with the profile. Brackets around a chunk id are stripped. Re-run on the 9: no tender to review for unread solvency except one (Jaume I, technical solvency), 3 no-gos with their reasons, 5 go to review on confidence.
- **Regression test / eval case:** `test_solvency_as_real_pliegos_state_it`, `test_alternatives_and_cumulative_criteria` (tests/test_citations.py), the bracket case in `test_field_checks`.

## 2026-11-20 · A verified quote, misread: false no-go on Correos
- **Symptom:** Correos (Documentum maintenance) got an automatic no-go by code: "requires ISO/IEC 27036 ... ISO/IEC 42001: not held". The pliego (p. 57) says the contractor "adoptará buenas prácticas y estándares ... tales como ISO/IEC 27001, ISO/IEC 27036, ISO/IEC 42001 y el NIST AI RMF": how to run the contract, not certifications needed to bid.
- **Found by:** first run with the real model on 9 tenders; checking the one automatic no-go against the pliego.
- **Root cause (extraction):** the `certifications` field asked for "certificaciones exigidas" without saying exigidas for what. The quote was literal, so the citation check passed: it proves the text is in the pliego, not that it was read right.
- **Fix:** the field now asks only for certifications the bidder must hold and prove to take part (solvency or admission), and excludes execution standards and certifications that only score points. The real check is the evals: Correos goes into the labelled set as a "go/review, not no-go by code" case, and code no-gos get their own precision measure.
- **Regression test / eval case:** eval case (to label): 20934973. No unit test: the misreading is the model's.

## 2026-11-20 · Model answers cut at max_tokens read as "not found" and as an uncited "go"
- **Symptom:** on the first real run, 7 of 48 calls stopped at the output cap (1,500 extraction, 1,000 decision). The cut extraction calls lost their tool call or part of it, so fields that are in the pliego came out `not_found`; both cut decisions parsed as "go" with an empty reason and no citation.
- **Found by:** the cost ledger (`output_tokens` equal to the cap) while asking why so many tenders went to review.
- **Root cause (model):** caps set by guess, and the response's `stop` reason ignored.
- **Fix:** caps in config (`analysis.extraction_max_tokens` 4,096, `decision_max_tokens` 2,048); a call cut at max_tokens marks its whole group `truncated` (never `not_found`), and a cut decision goes to review saying so. Every analysis is now saved to `runs/analyses/<entry>.json` with the calls' inputs and outputs, so a field's check can be traced to what the model saw and said.
- **Regression test / eval case:** `test_an_extraction_cut_at_max_tokens_is_truncated_not_not_found`, `test_a_decision_cut_at_max_tokens_goes_to_review`, `test_the_whole_analysis_is_saved_as_json` (tests/test_graph.py).

## 2026-11-20 · The CLI never read .env: model keys missing although set
- **Symptom:** `licita analyse` stopped at the first model call with "ANTHROPIC_API_KEY is not set" while the key was in `.env`; it also printed a Python traceback.
- **Found by:** first real run; Pablo confirmed the key was there.
- **Root cause (model):** `licita.env.load_env` existed and was never called; tests never noticed because they never need a key.
- **Fix:** `main()` loads `.env` before any command (shell variables win unless empty); a missing key prints one line and exits 1, and what was spent is still recorded.
- **Regression test / eval case:** `test_the_cli_loads_dotenv_before_any_command`, `test_dotenv_fills_missing_and_empty_variables_but_not_set_ones` (tests/test_env.py).

## 2026-11-20 · Section headings wrong on the first real pliego
- **Symptom:** on the first real PCAP (Zona Franca de Barcelona, 71 pages), 208 of 251 chunks were labelled "ANEXO IX > 10. TOTAL PBL": the table of contents set "ANEXO IX" pages before any annex, a budget table row ("10 TOTAL PBL con IVA 369.581,19 €") passed for clause 10, and the real headings ("11. Criterios de adjudicación", "F.2. Solvencia") were never detected. In the PPT, 109 of 113 chunks had no section. A signature stamp ("Docusign Envelope ID: ...") was glued to the first paragraph of every page.
- **Found by:** inspecting the chunks and the top hits per field group of the first downloaded pliego, before any model call.
- **Root cause (PDF parsing):** the heading rule was written from the synthetic pliego (numbered UPPER-CASE titles, no contents page, no running header). Real pliegos write titles in sentence case, open with a contents page and a cuadro de características lettered A-L, and repeat stamps on every page.
- **Fix:** a heading is a short line on its own (≤ 80 characters, not running on into a lower-case line) with a clause number, a Roman part in capitals, a cuadro letter ("F.2. Solvencia") or an annex titled in capitals; lines with amounts or percentages are table rows. Contents pages (3+ dot-leader lines) and lines repeated on half the pages are dropped. After the fix: 2 of 231 PCAP chunks and 2 of 102 PPT chunks without a section, and the solvency and staffing queries hit "F.2. Solvencia" and "F.3. Adscripción de medios".
- **Regression test / eval case:** `test_headings_as_real_pliegos_write_them`, `test_a_numbered_sentence_that_runs_on_is_not_a_heading`, `test_running_headers_and_contents_pages_are_dropped` (tests/test_documents.py).

## 2026-11-20 · Unread solvency could reach an auto-accepted "go"
- **Symptom:** if the turnover or similar-services requirement did not come out verified (retrieval missed its chunk, the model missed it, or its quote did not check), code compared nothing and raised no fail, so the tender went on to the decision model. The model got `"check": "not_found"` and was asked to lower its confidence, but a "go" at 0.92 would have been auto-accepted over solvency nobody checked.
- **Found by:** walking through the graph node by node with Pablo (what happens when the LLM misses a field that is in the pliego?). No real run hit it yet.
- **Root cause (rules):** a missing field was treated as "no requirement to fail" instead of "requirement unknown"; the safety net was a prompt instruction, which depends on the model obeying it.
- **Fix:** `unestablished()` in `licita.decide.requirements`: if economic or technical solvency is not `verified`/`explicit_none`, the `requirements` node sends the tender to review by code, naming the field and its check. A cited plain fail still wins (no-go). Same pass: ENS compared by category against the profile, chunks carry their section heading, a `scope` group (object, required staff) feeds the decision.
- **Regression test / eval case:** `test_solvency_not_found_goes_to_review_without_the_decision_model`, `test_an_invented_field_quote_is_caught_and_the_tender_goes_to_review` (tests/test_graph.py), `test_solvency_not_read_from_the_pliego_is_unestablished` (tests/test_citations.py).

## 2026-11-18 · Two certifications showed as one in the progress and the trace
- **Symptom:** the first full graph run printed `requirements: {..., "certification": "open"}` for a pliego that asks for ISO/IEC 27001 (held: pass) and ENS categoría MEDIA (open). The pass had disappeared.
- **Found by:** manual run of the graph on the synthetic pliego (the test had even asserted the collapsed value, with a comment "last one wins").
- **Root cause (rules):** every certification check was named `certification`, and the summary (CLI, SSE events, trace spans) is a dict keyed by name. The decision prompt got the full list, so the model saw both; a person reading the trace or the review screen would not.
- **Fix:** one requirement per certification, named after it (`certification ISO/IEC 27001`).
- **Regression test / eval case:** `test_candidate_with_pliego_gets_a_cited_go_auto_accepted` asserts both entries; `test_a_certification_the_company_lacks_is_a_plain_fail` (tests/test_citations.py).

## 2026-11-18 · A maintenance page would have been cached as the day's feed
- **Symptom:** PLACSP went into maintenance and answered every request, the ATOM feed included, with `200 OK` and a 187-byte HTML error page from its firewall. That page is well-formed XML, so `parse_page` read it as an empty feed page: 0 entries, no `next` link, walk "complete". `licita ingest` would have cached it as `<today>-head.atom`, and every later ingest that day would have read the error page from the cache. The new audit did not flag it either (no open tenders, no shares to compute).
- **Found by:** manual probe of the feed while the web page was down (no ingest had run yet, nothing was cached).
- **Root cause (ingestion):** trusting the HTTP status. A 200 was taken as "this is the feed", and the parser is lenient by design (missing elements are None, not errors).
- **Fix:** `FeedFetcher` checks the root element is an Atom `<feed>` before caching, and raises `NotAFeedError` otherwise. `licita ingest` reports it as a possible maintenance window, stores nothing and exits 1. The audit warns on pages with no entries at all.
- **Regression test / eval case:** `test_a_200_that_is_not_a_feed_raises_and_caches_nothing` (tests/test_fetch.py, with the real WAF page), `test_ingest_during_maintenance_says_so_and_stores_nothing` (tests/test_cli.py), `test_a_page_with_no_entries_is_flagged` (tests/test_audit.py).

## 2026-11-18 · Valor estimado not read: solvency would be checked against the wrong amount
- **Symptom:** the parser read only the budget (`TaxExclusiveAmount`). The feed also carries `EstimatedOverallContractAmount`, the valor estimado (budget plus extensions and modifications), which is what solvency clauses in the pliegos usually refer to. In the Policía tender it is double the budget (€177,678 vs €88,839).
- **Found by:** a field-coverage audit over the 14 cached pages (6,293 entries), while asking how we know the feed is parsed right.
- **Root cause (ingestion):** the parser was written from one reference entry and the fields the rules needed; nothing compared it with what the feed actually offers, and the existing tests take their expected values from the same XML, so a missing or misread field could not fail them.
- **Fix:** `Tender.estimated_value_eur` (present in 1,514/1,514 open tenders). Also `licita audit-feed` and an audit after every ingest: warns when a field goes missing in more open tenders than its baseline allows (the signature of a wrong XPath, which returns None silently) or when an entry does not parse (`FeedPage.skipped`). And a golden set of 11 varied tenders whose expected values are read on the PLACSP web page, not the XML.
- **Regression test / eval case:** `test_estimated_value_is_read_apart_from_the_budget` (tests/test_feed.py), tests/test_audit.py, tests/test_golden.py (pending the manual values).

## 2026-11-17 · Property auctions in the candidate inbox
- **Symptom:** the first real `licita inbox` listed three TGSS "subasta pública ... enajenación de inmuebles" as candidates for an IT consultancy.
- **Found by:** manual run on the real feed (11 candidates, 3 of them auctions).
- **Root cause (rules):** they carry no CPV, and a missing CPV was "open" (pass on to the documents) by design. Their CODICE contract type is 50, patrimonial: a sale of public property, not a contract to deliver.
- **Fix:** new `type` rule: contract type 50 is a direct no-go. Also, `cpv_prefix` never shortens below the 2-digit division, so a generic `70000000` cannot count as "broader than" the profile's `72x`.
- **Regression test / eval case:** `test_patrimonial_contract_is_a_no_go`, `test_division_70_is_not_broader_than_72` (tests/test_rules.py).

## 2026-11-17 · Feed walk hit the page cap: one page is not two days
- **Symptom:** `licita ingest` stopped at `max_pages=10` (4,546 entries, ~2 min, ~140 MB) without reaching yesterday's midnight; nothing said so.
- **Found by:** manual run on the real feed; dates per cached page.
- **Root cause (ingestion):** the D1 estimate "one page ≈ 2 days" came from a weekend head page (250 entries over 13-15 Nov). On a weekday PLACSP publishes ~3,000 updates a day in pages of ~500 entries (~15 MB): ~7 pages a day.
- **Fix:** incremental ingest (walk back only to the newest update already in the store; `--days` for a full window), `max_pages` 10 → 20, and a warning naming the unread gap when the cap cuts the walk.
- **Regression test / eval case:** `test_second_ingest_is_incremental`, `test_ingest_warns_when_the_page_cap_cuts_the_walk` (tests/test_cli.py), `test_max_pages_stops_the_walk_and_says_so` (tests/test_fetch.py).
