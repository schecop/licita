# ADR-0008: The front as a product, and the search as a background job

- **Date:** 2026-11-25
- **Status:** accepted; the variant decided on 26 Nov (see «Outcome of the comparison»)

## Context
Pablo's review (22 Nov) called the first front a developer's review portal. Since 24 Nov nobody reviews by hand (discarded / candidate / question), so the review form had no reason to exist. The new front is for a company already logged in: it starts a search and follows it, manages its tenders (stage, notes, trash), reads each analysis next to its pliego, and keeps its profile alive. A search reads the feed, the rules and every candidate's pliegos: minutes, so the person must be able to leave and come back.

## Decision
- **Stack (Pablo, 25 Nov):** Tailwind v4, shadcn-style components written over `radix-ui`, lucide, motion, React Router, Recharts, react-pdf. Exact versions, each at least two weeks old.
- **Three variants over one data layer**, to compare before building the final one: A Bandeja (list + side panel), B Pipeline (kanban by stage + full-page detail), C Copiloto (a conversation with the agent log inline + split PDF/reasoning). Same API, same shared components (`web/src/components/`); only the shell and the home differ.
- **The search is a background job** (`licita.jobs`): an asyncio task in the API process, its events appended to `runs/jobs/<id>.jsonl`, streamed as SSE with an `id` per event. The browser's EventSource reconnects with Last-Event-ID and the API replays from there; the front keeps one job store for the whole app, so the header shows the progress from any screen. One search at a time: a second click joins the first.
- **What the job runs ($0):** the real feed (cache-first, throttled, the newest `search_max_pages` pages; `LICITA_TODAY` pins the day and skips the network) and the real rules over the live profile; each candidate's saved analysis is replayed, because pliegos cannot be downloaded by script (D1) and the API budget is nearly spent.
- **What the company does is its own state** (`licita.tracking`): stage, notes and trash per tender, with an append-only history; it never changes Licita's decision. Discarding asks why (Pablo, 25 Nov): the reason is kept (a future label) and, when it says something lasting, becomes a profile suggestion the company accepts, edits or dismisses. Only an accepted one becomes a fact.

## Alternatives considered
- **A task queue (Celery, RQ, SQS):** retries and workers on other machines, which one company and one nightly job do not need; the JSONL file already gives resume and history.
- **Polling a status endpoint:** simpler server, but no step-by-step log, and the log is what shows the person the work being done.
- **Applying discard reasons to the profile directly:** faster learning, but the live profile drives the rules and the decision; a wrong automatic change would silently discard good tenders, the one failure the system must not have.
- **Three throwaway HTML mock-ups:** faster to draw, but nothing reusable; Pablo chose variants inside `web/`.

## Consequences
- The review endpoint and form are gone; `data/labels/reviews/` is no longer written.
- A job's task dies with the process: a restart mid-search leaves the job `lost` (its log is kept). Fine for one process; a second API worker would need the job state outside memory.
- The free-text profile chat answers open questions only (with `LICITA_LIVE=1`); free text that creates a new fact is not built.
- After Pablo picks a variant: delete the other two and the switcher, split the bundle (pdf.js and recharts on demand), and add tests for the flows (restore from the trash, citation → page).

## Outcome of the comparison (26 Nov)
A UI/UX review by an Opus agent (product and GTM view), accepted by Pablo: **one app at `/app`**, combining the three.
- A's frame and inbox are the daily loop: «Hoy», with C's sentence and B's three KPIs on top. The list is grouped «Encajan» / «Dudosas» / questions / «Descartadas por Licita».
- C's split tender page: the reasoning beside the pliego, where a citation opens its page highlighted. It is the moment that sells the product. On phones it becomes two tabs, Análisis and Pliego, and a citation switches to the pliego.
- B's kanban as «Seguimiento», only for the tenders the company chose to follow, with the upcoming deadlines beside it.

Variants and their switcher deleted; `/a`, `/b` and `/c` redirect to `/app`. The search summary draws the funnel (2.848 open → 5 to read), and the landing hero shows the cited page with the quote lit. Bundle split (27 Nov): the landing loads ~221 kB gzipped instead of 530; the app loads after login, pdf.js with the pliego, recharts with the criteria. A chunk that fails to download (a deploy, a dev reload) reloads the page once; any other render error shows a friendly screen.

