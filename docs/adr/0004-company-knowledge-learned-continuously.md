# ADR-0004: Company knowledge learned continuously, as versioned facts

- **Date:** 2026-11-22
- **Status:** accepted (Pablo, 22 Nov: design, SQLite, 3 follow-ups)

## Context
Labelling the first nine tenders, three go / no-go calls depended on things `profile.yaml` does not say: whether the company can work on site every day in another province, whether it has delivered compliance consulting (ENS, RGPD, ISO 27001) to clients, whether its developers work with a given stack. The labeller (and the model) filled the gap with a guess. A consultant would ask the company, once, and use the answer for every later tender.

A static profile filled in on day one cannot anticipate every question the pliegos raise, and grows stale (certifications expire, turnover changes each year). In production, and on the web, knowing the company has to be a continuous process: every tender analysed may reveal a fact the decision needs and nobody has asked for yet.

## Decision
**The company is a set of facts that grows as tenders are resolved.**

- **A fact** is a value for a key of a taxonomy (`delivery.onsite`, `services.lines`, `tech.stack`, `vendors.partnerships`, `staff.certifications`, `staff.profiles`, `track_record.projects`, `commercial.terms`...), with provenance: source (`onboarding`, `question`, `correction`, `manual`), the tender that raised it, who answered, when, and an optional `valid_until`.
- **The taxonomy is data, not columns.** `fact_keys` holds each key with a version and a JSON schema (required sub-fields, types). Adding a field to a key is a new version of its schema; facts stay valid under the version they were validated against. Every schema has an `extra` object for what a company wants to add without changing the schema; the decision model reads it as text.
- **Facts are never overwritten.** A new answer supersedes the current fact (`superseded_by`); history stays.
- **Questions are generic and asked once.** When a decision needs a fact the company has not given (or one that is incomplete or stale for the sub-field needed), the decision returns `needs_info` with the key and a question that names no tender. An open question per company and key: a second tender that needs it is linked to the same question, which raises its priority. Priority: number of open tenders waiting, nearest deadline.
- **An answer is validated by code before it is stored.** A cheap model turns the free-text answer into a value for the key's schema; code checks it against the schema. If required sub-fields are missing, Licita asks back for those only. After 3 follow-ups the fact is stored as `incomplete` with what there is, and the question is flagged for review. Every turn (question, answer, extracted value, what was missing) is kept.
- **Answering re-decides what was waiting.** Only the decision node runs again for the tenders linked to the question; no new extraction.
- **Every decision records the facts it used** (`decision_facts`), so a decision can be reproduced, a label states the knowledge it was made under, and a correction can later be traced to the fact that was missing or wrong.
- **One SQLite file** (the same `data/licita.db` as the tenders), with `company_id` on every row from day one.
- `data/company/profile.yaml` becomes the onboarding seed: loaded once as facts with source `onboarding`.

Tables: `fact_keys(key, version, ...)`, `company_facts`, `open_questions`, `question_turns`, `question_tenders`, `decision_facts`.

## Alternatives considered
- **A bigger `profile.yaml` filled in up front:** cheaper today, but it guesses which questions matter, never learns, and cannot be edited from the web or by several people at once.
- **One column per field:** every new field a migration, and no way for a company to add its own.
- **The model judges whether an answer is complete:** the same model that extracts would grade itself. Code checks the schema, as it checks citations (ADR-0001).
- **Ask every gap at once (a long questionnaire):** companies do not fill in long forms; asking when a real tender needs the answer gives the question a reason and a priority.

## Consequences
- The decision can say "I don't know" with a precise question instead of guessing: a third outcome next to go and no-go, routed to the review inbox, which becomes also where the company completes its knowledge.
- A measurable learning curve for the README: the share of tenders ending in `needs_info` should fall as facts accumulate.
- Labels must record the facts the decision was made under; the gold decision for a tender can be `needs_info(key)`, and the eval can check the model asked the right question.
- **Not built now (TODO, the hooks exist):** learning from corrections in the review inbox (a reviewer turns a go into a no-go and says why: extract the fact or preference behind it; `source: correction`, `origin_tender` and `decision_facts` are there for it); expiry and refresh questions from `valid_until`; promoting a field companies keep putting in `extra` into the schema; per-company taxonomy versions for multi-client mode.
