# ADR-0011: The deployment is cut; the product runs locally and the video is the demo

- **Date:** 2026-11-27
- **Status:** accepted

## Context
The must scope said "deployed on AWS" and "Done when" asked for "a public URL that shows the
day's real tenders". By 27 Nov the week had used 24 h of a ~22 h budget, and the Claude x
HappyRobot hackathon is on Sat 28. Every other must is done and measured (evals, cascade with
three outcomes, coach, MCP, front, README).

The deployment shape was never simple here. Licita keeps its state on disk: SQLite (tenders,
company facts, tracking), the downloaded pliegos, a search job that outlives its request, and a
daily ingestion. Weighed on 27 Nov, from the providers' docs:
- **ECS Express Mode** (the earlier plan): Fargate has no persistent disk, so it needs EFS or RDS.
- **Vercel, all in:** functions have a read-only disk (`/tmp` per instance, lost when it stops),
  so SQLite cannot persist; the background job stops when the instance scales down; doing it
  properly means Postgres + Blob + Schedules + a queue (~5-8 h).
- **Vercel front + a small AWS box with a disk:** no code changes, ~2-3 h, a server to maintain.
- **A static demo on Vercel:** every GET of the real API exported to JSON, SSE replayed in the
  browser, writes per visitor; ~2.5-3 h, no live data.

## Decision
No deployment this week (Pablo, 27 Nov). The product runs locally (README, "Run it"), on the
saved tenders of 21 Nov, and the 2-minute video is the demo. "Done when" becomes: the README
shows the measured numbers (done) and there is a 2-minute demo video; the public URL is dropped.
The video does not need a deployment: its UI captures are taken from localhost.

## Alternatives considered
- **The static demo on Vercel:** the cheapest public URL, $0 and nothing to abuse, but ~2.5-3 h
  the hackathon needs more, and it would still be a snapshot, not the daily product.
- **A live deployment (any shape above):** the real product, at 2-8 h plus a server to keep
  safe (the API has endpoints that call paid models with `LICITA_LIVE=1`).

## Consequences
- No public URL in the portfolio: the README and the video carry the evidence.
- The daily ingestion stays a command (`licita ingest`), not a scheduled job; the "AWS
  deployment" core skill is not exercised in this PoC.
- The MCP server stays local (stdio); remote use (HTTP, a token per company, a cap on searches)
  goes with a future deployment.
- Revisit: the static demo first (design in `private/PLAN.md`, D6), then a live shape with
  persistence if the product continues.
