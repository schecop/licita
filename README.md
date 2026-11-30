# Licita

**An AI agent that finds the public tenders a small company can win, and proves why.**

https://github.com/user-attachments/assets/240e5809-5e96-4c82-88c6-2796f2ba7d35

<sub>Demo video (74 s, muted by default; on-screen text in Spanish). Music: "Deliberate Thought" and "Funkorama" by Kevin MacLeod (incompetech.com), licensed under CC BY 4.0.</sub>

- **Screens Spain's public procurement feed** (~3,000 updates a day) down to the **~17 tenders a day** worth reading in full, then reads their documents and decides each one.
- **85% of tenders routed correctly**, up from 45% after a root-cause review of every error; **no winnable tender discarded** in the labelled set.
- **Every discard is proven,** never a hunch: by a rule, by a requirement computed by code, or by the model citing the tender's clause and the company fact it contradicts, both checked by code.
- **~$0.01 per tender** analysed, end to end.
- **A self-improvement loop that refuses to ship noise:** it diagnoses its own errors, proposes fixes and keeps one only if it survives a placebo-tested rule.

**Built with:** LangGraph multi-step agent · hybrid RAG (BM25 + Voyage embeddings + reranker) · Claude Haiku 5.5 / Sonnet 5.5 with strict tool schemas · evals on hand-labelled data with a held-out split · Langfuse tracing · FastAPI + SSE · React + TypeScript · MCP server

---

## The problem

Small companies miss tenders they could win. Each public tender comes with long, messy PDFs (*pliegos*) where the requirements hide: turnover thresholds, certifications, staff, on-site presence. Checking them takes hours per tender, so most are never read. A single prompt over the PDFs is not reliable enough to trust: it misses clauses, invents requirements and cannot say why.

## What the company sees

Nobody reviews by hand. Every tender ends in one of three outcomes:

![The day's view: 3 tenders that fit, 2 doubtful ones to read, 15 discarded with their clause](docs/img/today.png)

| Outcome | When |
|---|---|
| **Discarded** | a no-go with a proof: a rule (region, budget...), a requirement the company plainly fails (computed by code), or an excluding requirement whose clause quote checks in the pliego and whose contradicting company fact exists ("on site in Madrid, 8 h a day" vs. a company on site only in Catalonia) |
| **Candidate** | any go, and any no-go without a proof (unless the model's confidence reaches 0.90): a wrong candidate costs minutes of reading, a wrong discard loses the tender |
| **Question to the company** | the decision hangs on a fact Licita does not know; the answer is stored and reused for every later tender |

Each decision lists its reasons for and against **before** the verdict, so the verdict rests on both sides instead of being justified after the fact.

## How it works

```mermaid
flowchart LR
  A[PLACSP ATOM feed] --> B{Rules: status, type, CPV, budget, deadline}
  B -- plain no-go --> X[Discarded, cited]
  B -- open --> C[Pliegos: PDF text, ticked boxes ☒/☐, stamps removed]
  C --> D[Hybrid retrieval: BM25 + voyage-4 → rerank-2.5]
  D --> E[Extraction per field group, strict schemas, quotes checked by code]
  E --> F[Requirements vs live company profile, by code]
  F -- plain fail --> X
  F -- open --> G[Decision: reasons for / against with proofs, then verdict]
  G -- proven no-go --> X
  G -- go or doubtful --> H[Candidate, with reasons]
  G -- unknown fact --> Q[Question to the company → new fact]
  Q -. answer .-> F
```

- **Deterministic rules before the model.** What code can decide (CPV, budget, deadline, a solvency threshold the company plainly fails), code decides; the model only judges what is left open.
- **Citations checked by code.** Every extracted value and every proof carries a chunk id and a literal quote; a quote that is not in the text is a failure, never a value.
- **A company profile that learns.** Answers and corrections are versioned facts, read by the rules and by the decision; a question is asked once.
- **Observable and metered.** One Langfuse trace per tender; every paid call goes into a ledger with a hard budget cap.
- **Ask Claude about any tender.** A read-only MCP server (`list_tenders`, `get_tender`, `search_pliego`) lets a consultant's own Claude answer questions the front does not foresee, with Licita's citations ([ADR-0009](docs/adr/0009-mcp-server-read-only.md)).

![A tender discarded with its proof: the clause requiring on-site work in Madrid, quoted on the left, and highlighted on page 20 of the original technical pliego on the right](docs/img/discard-with-proof.png)

<sub>A tender discarded with its proof: the quoted clause, highlighted in the original document.</sub>

## How I know it works

20 tenders labelled by hand from the rendered PDFs (10 dev / 10 held out). Every change has its hypothesis, test, numbers and decision in [`docs/experiments.md`](docs/experiments.md) (E1-E24); every real failure and its fix in [`FAILURES.md`](FAILURES.md).

| Measure | Value |
|---|---|
| Winnable (labelled go) tenders discarded | 0 of 2 |
| Tenders routed correctly | 85% (17/20) at the 0.90 threshold; was 45% before the review (E16-E24). Flat from 0.50 to 0.95: every model discard rests on a proof, none on the stated confidence |
| Candidates that were no-gos (the cheap error) | 3 of 20 |
| Model discards resting on a code-checked proof | 100% |
| Fields extracted correctly | 92% (184/200) |
| Labelled clause retrieved among the chunks read | 94% dev / 96% held out |
| Cost per tender | ~$0.011 (extraction $0.008, decision $0.002, reranker $0.001) |
| Feed funnel, 5 days | 2,848 open tenders → 83 after the rules |

<details>
<summary>Per field</summary>

| Field | Accuracy | Field | Accuracy |
|---|---|---|---|
| economic solvency | 95% | budget | 100% |
| technical solvency | 70% | estimated value | 100% |
| certifications | 90% | max duration | 85% |
| classification | 100% | contract object | 100% |
| required staff | 85% | place of execution | 95% |

</details>

**How the 45% became 85%:** not by tuning prompts. Reading every error showed the rules never used what the company had answered, the eval was scoring the wrong thing (decision accuracy on a set of no-gos, while the product fails when it loses a go), and the model's confidence was a number it wrote *before* its reasons. Fixes: a live company profile, three outcomes scored against a "never lose a go" gate, reasons before the verdict, and discards on code-checked proofs instead of stated confidence.

**Caveats, stated plainly:** 20 labels and one pass per tender; the same 20 guided most changes, so 85% is optimistic; with 2 labelled gos the gate is weak evidence. More go and borderline labels are the next step.

## The coach: safe self-improvement

A loop that improves the extraction on its own, under rules that keep it honest ([ADR-0007](docs/adr/0007-coach-diagnoses-then-edits-field-specs.md), E20-E23):

1. **Diagnose before acting.** For each error it sees the passage the model read, the passage holding the answer, and the labeller's note. It sorts each pattern into "mine to fix" (the field's spec) or "a person should look": a doubtful label, a schema gap, a PDF-reading problem, a scorer problem.
2. **Propose variants** of a field's spec and measure them in stages, stopping early when a variant can no longer pass.
3. **Keep only what survives a rule fixed before the run**, confirmed on fresh repeats, with a **placebo** (an unchanged spec) in every round that must never pass.
4. **Measure once on the held-out half**, which the coach never sees.

What building it taught:
- **Test the safety rule before trusting it.** The first keep rule passed 9 of 9 variants. An A/A simulation through its own code showed it kept a no-change placebo **36%** of the time. Hardened, it keeps it **0.5%** of the time, and in the real run the placebo was rejected 2 of 2 times.
- **"A person should look" is the riskiest output.** Its first two hand-offs were both wrong (one was ticks the PDF text had lost, which led to fixing the PDF reading). With the labellers' notes and no examples drawn from the data it judges: 2 of 2 right.
- **It does not ship what does not generalise.** Dev rose 90.6% → 94.4%; on the held-out half the change was −0.5 points (−3.3 .. +2.4): no gain shown, no harm. One general rule was adopted; a fix that paraphrased dev documents was not.

## Design decisions

| Decision | Why | ADR |
|---|---|---|
| Citations checked by code, one mechanism for every model | a decision without a verified quote is not trusted | [0001](docs/adr/0001-citations-checked-by-code.md) |
| PyMuPDF text + in-memory hybrid retrieval, no OCR | real pliegos are born digital; scans are flagged, not guessed | [0002](docs/adr/0002-pdf-parsing-and-in-memory-hybrid-retrieval.md) |
| Solvency as the pliego states it, amounts computed by code | "1.5 x the annual value" must be compared, not paraphrased | [0003](docs/adr/0003-solvency-as-the-pliego-states-it.md) |
| Company knowledge learned continuously | no static profile covers every tender; facts asked once, versioned | [0004](docs/adr/0004-company-knowledge-learned-continuously.md) |
| Haiku 5.5 for extraction and decision, Sonnet 5.5 for the coach | quality per dollar measured on the labels | [0005](docs/adr/0005-model-choice.md) |
| Voyage embeddings + reranker, small-to-big for solvency | recall 83% → 94% dev, 82% → 96% held out; whole-pliego context read worse | [0006](docs/adr/0006-retrieval-voyage-rerank-and-small-to-big.md) |
| The coach diagnoses first, edits field specs, keeps by a placebo-tested rule | the first coach edited a surface with no field rules and could not pass its own rule | [0007](docs/adr/0007-coach-diagnoses-then-edits-field-specs.md) |
| The front as a product; the search as a background job streamed over SSE | a search takes minutes: the person can leave and come back; three variants compared before building one | [0008](docs/adr/0008-front-product-and-background-search.md) |
| A read-only MCP server over the saved analyses | the consultant's own Claude reasons (and pays); Licita hands it data with citations | [0009](docs/adr/0009-mcp-server-read-only.md) |
| The demo video generated from code (Remotion), from automated captures | reproducible with one command; chosen over HyperFrames in a bake-off on the same scene | [0010](docs/adr/0010-video-tooling.md) |
| Deployment cut; it runs locally and the video is the demo | no time left in the week; a static demo of the saved data is the next step designed | [0011](docs/adr/0011-deployment-cut.md) |

## Limits

- **Few gos to evaluate on.** Winnable tenders are rare by nature, so 2 of 20 labels are gos.
- **Small samples:** 10 + 10 labels; differences under ~5 points are noise.
- **One labeller,** with conventions written in each label's notes.
- **Technical solvency (70%)** is the weakest field.
- **Pliegos downloaded by hand:** PLACSP rejects scripted document downloads; the feed is read by script.
- **No OCR:** scanned annexes are flagged, not read.
- **A proof is as good as the profile:** "the company has no audit profile" assumes its list of profiles is complete.
- **Not deployed:** it runs locally (below), on the tenders of 21 Nov 2026; the daily ingestion is a command, not a scheduled job. Cut for time ([ADR-0011](docs/adr/0011-deployment-cut.md)); the next step designed is a static demo of the saved data.

## Run it

```bash
uv sync
cp .env.example .env          # ANTHROPIC_API_KEY, VOYAGE_API_KEY, Langfuse keys
uv run pytest                 # 262 tests; never call a live model or PLACSP
uv run licita ingest          # today's PLACSP feed into SQLite (cached, throttled)
uv run licita inbox           # candidates after the rules
uv run licita analyse 20967808 --today 2026-11-21   # one tender end to end (~$0.011)
uv run licita eval --split all                       # score the saved analyses ($0)
uv run licita coach           # the coach's plan and cost; --run to run it
uv run licita mcp             # the read-only MCP server, for Claude Desktop or Claude Code
uv run uvicorn licita.api:app                        # the API the front reads (:8000)
cd web && npm install && npm run dev                 # the front (:5173)
cd video/remotion && npm install && npm run render   # the demo video (music mp3s: video/assets/LICENSE-music.txt)
```

## Repo map

- `src/licita/`: `placsp/` feed · `rules.py` · `documents/` PDF and chunking · `retrieval/` · `extract/` fields, specs, citations · `decide/` requirements and decision · `profile.py` + `knowledge.py` live company profile · `graph.py` LangGraph · `evals/` · `coach/` · `api.py`
- `prompts/`: extraction, decision and coach prompts; `field_specs.yaml`, the field specs the coach may edit
- `data/labels/`: the 20 labelled tenders, with notes · `data/company/`: the fictional company
- `scripts/`: one script per experiment (retrieval, reading, decision A/B, A/A simulation, funnel audit...)
- `docs/`: experiments log, ADRs, model research · `FAILURES.md` · `web/`: React + TypeScript front
- `video/`: the demo video as code: `capture/` automated captures (Playwright), `remotion/` one scene per file, every on-screen text and number in `src/script.ts` with its source

The company is fictional; every tender is public data from PLACSP. Built in one week as part of a four-project sprint. Code under the [MIT licence](LICENSE).
