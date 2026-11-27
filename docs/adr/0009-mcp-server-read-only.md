# ADR-0009: MCP server, read-only, three tools over the saved analyses

- **Date:** 2026-11-26
- **Status:** accepted

## Context
A tender consultant asks questions the front does not foresee: why one tender was discarded,
which candidates ask for a certification, how two budgets compare. A chat on the web would
answer them too, but its model would run on Licita's budget ($15 in total), and it would need its
own agent loop, history and abuse limits. Through MCP the consultant's own Claude does the
reasoning (and pays for it) and can mix Licita with what they already have open (mail,
spreadsheets). Licita's job is to hand it data it can trust, with the citations.

## Decision
- **SDK:** the official Python SDK `mcp` (2.x, `MCPServer`), over **stdio**: Claude Desktop and
  Claude Code start `uv run licita mcp` as a child process. No server to host.
- **Read-only, three tools** (`src/licita/mcp_server.py`), all annotated `read_only_hint`:
  - `list_tenders(outcome?, company_id?)`: the three outcomes (discarded / candidate / question)
    with reason, buyer, budget, deadline and the company's stage. $0.
  - `get_tender(tender, company_id?)`: the decision with its reasons for and against, each cited
    as document, page and quoted text, `proven` per no-go reason, the rule results, the
    requirement checks, the extracted fields with their citations, and the company facts used. $0.
  - `search_pliego(tender, query, k)`: the pipeline's own hybrid retrieval (BM25 + Voyage
    embeddings, fused by rank, reranked) over the downloaded pliegos, for what no field answers.
    The pliego chunks are already embedded, so a search costs one query embedding and one rerank
    (~$0.0003, measured), cached by exact text, written to the ledger and refused past the cap.
- **Same data as the API** (`runs/analyses/`, the SQLite stores, `data/pliegos/`), read directly:
  no HTTP hop, nothing to keep running.
- **No model on Licita's side.** Tool descriptions are the prompt the client chooses tools by, so
  they say what each returns and when to use it; the server instructions ask to quote citations
  as given.
- **`company_id` is a parameter now**, defaulting to the configured company, and any other value
  is an error that names multi-client as the next step: then only the data layer changes.

- **Written for a consumer, not the developer (27 Nov).** The first real question through the
  server came from a Claude Code session inside this repo: it read the raw analysis, saw a
  requirement citation that disagreed with the decision's, and offered to log a bug (it was one:
  FAILURES.md, 26 Nov). A consultant in claude.ai would not get that tone (no CLAUDE.md), but
  would get the same contradictory data. So:
  - **nothing leaves the server unchecked:** a certification's quote must name it (the same
    check as the replay), else "sin cláusula verificada", and a "no cumple" without its clause is
    served "por valorar"; a field whose quote did not check is "no encontrado", never a value;
  - **plain words:** each decision and reason carries its `basis` (rules or a proof checked by
    code, or the model's judgement); verdicts as cumple / no cumple / por valorar; no chunk ids,
    check codes, node names or costs. `LICITA_MCP_DEBUG=1` adds them under `debug`;
  - **honest instructions:** say "unverified" plainly, never guess, never speculate about how
    Licita works inside. Hiding a doubt is not the aim: not producing one code could have caught is.

## Alternatives considered
- **A chat on the web:** the same tools behind our own agent loop; the model on our budget, and
  more to build. The tools are plain functions, so it can come later on top of them.
- **MCP over HTTP (streamable) from the FastAPI app:** needed only once deployed and shared; the
  same functions serve it then.
- **Write tools (answer a question, discard, accept a suggestion):** writes go through rules and
  schemas ("a no-go discards only on proof", "a suggestion is applied only by the company"); a
  chat must not be a way around them. Left out on purpose.
- **A semantic cache of questions:** a near-identical question would reuse another's passages;
  each search costs a fraction of a cent, and mixing answers for "similar" questions about
  requirements is the error this product must not make. Exact-text caching only.

## Consequences
- Checked over real stdio on the 20 analysed tenders: 20958050 returns its proven no-go with
  PCAP p. 8; "certificación ISO 27001" finds the award criterion (PCAP p. 13: 1.5 points, not a
  requirement) in $0.00027. Tests drive the server with a real MCP client in-process
  (`tests/test_mcp.py`), on the hashing embedder, no network.
- The answer is only as fresh as the saved analyses: the MCP never runs the graph.
- Langfuse does not trace MCP calls yet (cost is on the ledger); worth adding to see which
  questions repeat, a hint for new extraction fields.
- Revisit: HTTP transport with the AWS deployment; write tools only behind the same checks the
  API applies; multi-client with `runs/fits/<company>/` (PLAN.md, next step).
