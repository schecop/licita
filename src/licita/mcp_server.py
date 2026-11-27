"""Licita over MCP: a consultant asks Claude about the tenders, Claude calls these tools.

    uv run licita mcp            # stdio; Claude Desktop / Claude Code start it as a child process

Read-only by design. Writing to the company (a discard, a fact, an accepted suggestion) goes
through rules and schemas that a chat must not bypass, so no tool here writes. No model runs on
this side: the client reasons, Licita hands it data with its citations. Three tools:

- `list_tenders`: what Licita decided for each analysed tender (the saved analyses, $0);
- `get_tender`: one tender's decision with its proofs (document, page, quoted text), the fields
  extracted with their citations, the requirement checks and the company facts they used ($0);
- `search_pliego`: the pipeline's own hybrid retrieval (BM25 + embeddings, fused by rank, then
  reranked) over the tender's downloaded pliegos, for the questions no field answers. The
  pliego chunks are already embedded (data/embeddings.db), so a question costs one query
  embedding and one rerank, both cached by exact text, both on the ledger and under the cap.

`company_id` is a parameter of the tools that depend on the company, defaulting to the
configured one: multi-client (several companies on the same pliegos) is the project's next
step, and then only the data layer below changes, not this interface.

Written for a consumer (a consultant in Claude), not for the developer (27 Nov), after a
session that read the raw analysis noticed a citation that disagreed and offered to log a bug:
- nothing leaves the server that code has not checked: a certification's quote must name that
  certification (`_served`), else the requirement is served "sin cláusula verificada", and a
  "no cumple" without its clause is "por valorar"; a field whose quote did not check is "no
  encontrado", never a value;
- plain words instead of internals: each decision and reason says how it is backed (`basis`:
  rules or a proof checked by code, or the model's judgement); no chunk ids, check codes, node
  names or costs. `LICITA_MCP_DEBUG=1` adds them under "debug", for the operator;
- the instructions ask the client to say "unverified" plainly, never to guess or to speculate
  about how Licita works inside. Hiding a doubt would be worse: the citations are the trust.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from licita import budget
from licita.answers import open_knowledge
from licita.config import AppConfig, load_config
from licita.decide.requirements import names_certification
from licita.documents.chunk import Chunk, chunk_pages
from licita.documents.pdf import read_pdf
from licita.env import MissingSecretError
from licita.knowledge import KnowledgeStore
from licita.llm.factory import build_embedder, build_reranker
from licita.llm.metered import Call
from licita.profile import load_profile
from licita.retrieval.embed import Embedder
from licita.retrieval.hybrid import HybridIndex
from licita.retrieval.rerank import Reranker
from licita.store import Store
from licita.tracking import TrackingStore

ANALYSES = Path("runs/analyses")
Outcome = Literal["discarded", "candidate", "question"]

# a search's cost, planned before it runs (budget.check): one query embedding (~30 tokens) and
# one rerank of `rerank_candidates` chunks (~20 x 300 tokens at $0.05/M ~ $0.0003), rounded up
SEARCH_PLAN_USD = Decimal("0.001")

INSTRUCTIONS = """\
Licita reads Spain's public tenders (PLACSP) every morning, reads their documents (pliegos) and
decides go / no-go for a company, citing the exact clause. Every outcome is one of: discarded
(a cited no-go), candidate (any go, or a no-go without proof), question (Licita needs a fact
from the company).

How to answer:
- Quote the citations as given (document, page, quoted text): they are what makes the decision
  trustworthy. Lead with the citations that support the decision.
- Each finding says how it is backed (`basis`): checked by code against the pliego and the
  company's data, or the model's judgement. Say which, in plain words; a judgement is not a
  fact.
- Some items say "unverified" (no clause that code could check). Say so plainly ("el pliego no
  lo deja claro" / "esto no está verificado"); never fill the gap with a guess, and do not
  speculate about how Licita works inside.
- Never present a candidate as a sure win, nor a discarded tender as a sure loss without its
  cited reason. The data is in Spanish; answer in the user's language."""

UNVERIFIED = "sin cláusula verificada"
VERDICTS = {"pass": "cumple", "fail": "no cumple", "open": "por valorar"}
RULES = {"pass": "cumple", "fail": "no cumple", "open": "no se puede saber por el anuncio"}


class ToolInputError(ToolError):
    """A bad argument or a refused call, explained so the model can correct it or say why."""


@dataclass
class Licita:
    """The data behind the tools: the same files and stores the API reads."""

    cfg: AppConfig
    analyses: Path = ANALYSES
    embedder: Embedder | None = None  # None: built from `llm.embeddings` on the first search
    reranker: Reranker | None = None
    rerank: bool = True  # False: no reranker even if configured (tests)
    # the operator's view: adds the internals (chunk ids, field checks, which node decided,
    # the analysis cost) under "debug"; a consumer never needs them (LICITA_MCP_DEBUG=1)
    debug: bool = False
    ledger: Path = budget.LEDGER
    calls: list[Call] = field(default_factory=list)
    _indexes: dict[str, HybridIndex] = field(default_factory=dict)

    # --- helpers ------------------------------------------------------------------------------

    def _company(self, company_id: str | None) -> str:
        default = self.cfg.knowledge.company_id
        if company_id in (None, "", default):
            return default
        raise ToolInputError(
            f"unknown company {company_id!r}: only {default!r} has analyses (several companies "
            "on the same tenders is the next step of the project)"
        )

    def _analysis(self, number: str) -> dict[str, Any]:
        n = number.strip().rsplit("/", 1)[-1]
        p = self.analyses / f"{n}.json"
        if not n.isdigit() or not p.exists():
            known = ", ".join(sorted(q.stem for q in self.analyses.glob("*.json"))[:30])
            raise ToolInputError(f"no analysis for tender {number!r}; analysed: {known}")
        data: dict[str, Any] = json.loads(p.read_text("utf-8"))
        return data

    def _feed(self, number: str) -> dict[str, Any]:
        store = Store(self.cfg.placsp.db_path)
        try:
            t = store.get(number)
        finally:
            store.close()
        if t is None:
            return {}
        return {
            "buyer": t.buyer,
            "placsp_url": t.url,
            "budget_eur": float(t.budget_eur) if t.budget_eur is not None else None,
            "submission_deadline": t.deadline.isoformat() if t.deadline else None,
            "cpvs": t.cpvs,
            "nuts": t.nuts,
        }

    def _pliegos(self, number: str) -> Path:
        return self.cfg.analysis.pliegos_dir / number

    @staticmethod
    def _cite(c: dict[str, Any] | None) -> dict[str, Any] | None:
        """A stored citation as a reader wants it: the document, the page, the quoted text."""
        if not c:
            return None
        chunk = str(c.get("chunk", ""))
        doc = chunk.split(":", 1)[0] if ":" in chunk else chunk
        out = {"document": doc, "page": c.get("page"), "quote": c.get("quote")}
        if doc == "feed":
            out["document"] = "feed PLACSP"
        return out

    @staticmethod
    def _served(name: str, c: dict[str, Any] | None) -> dict[str, Any] | None:
        """A requirement's citation, checked before it leaves the server: a certification's
        quote must name that certification (the 26 Nov failure: every certification carried the
        first one's clause). One that does not is dropped, never served wrong."""
        cite = Licita._cite(c)
        if cite is None or not name.startswith("certification "):
            return cite
        if names_certification(str(cite["quote"] or ""), name.removeprefix("certification ")):
            return cite
        return None

    @staticmethod
    def _basis(o: dict[str, Any]) -> str:
        """How the decision is backed, in plain words."""
        by = o.get("by")
        if by == "rules":
            return "reglas del anuncio (CPV, importe, plazo, zona), comprobadas por código"
        if by == "requirements":
            return "requisito del pliego que la empresa no cumple, comprobado por código"
        if by == "model" and o.get("proven"):
            return (
                "valoración del modelo, con una prueba comprobada por código (la cláusula y el "
                "dato de la empresa que la contradice)"
            )
        if by == "model":
            return f"valoración del modelo (confianza {o.get('confidence')}), sin prueba comprobada"
        return "sin decisión: faltan datos para decidir"

    @staticmethod
    def _status(o: dict[str, Any]) -> Outcome:
        if o.get("needs_info") and o.get("status") != "discarded":
            return "question"
        return "discarded" if o.get("status") == "discarded" else "candidate"

    # --- tools --------------------------------------------------------------------------------

    def list_tenders(
        self, outcome: Outcome | None = None, company_id: str | None = None
    ) -> dict[str, Any]:
        company = self._company(company_id)
        tr = TrackingStore(
            self.cfg.placsp.db_path, company, self.cfg.knowledge.trash_retention_days
        )
        try:
            states, purged = tr.states(), tr.purged()
            rows = []
            for p in sorted(self.analyses.glob("*.json")):
                n = p.stem
                if n in purged:
                    continue
                a = json.loads(p.read_text("utf-8"))
                o = a["outcome"]
                status = self._status(o)
                if outcome is not None and status != outcome:
                    continue
                st = states.get(n) or tr.state(n)
                fields = a.get("fields") or {}
                rows.append(
                    {
                        "tender": n,
                        "title": a["title"],
                        "outcome": status,
                        "decision": o.get("decision"),
                        "basis": self._basis(o),
                        "reason": o.get("reason", ""),
                        "needs_from_company": [
                            x["key"] if isinstance(x, dict) else x
                            for x in o.get("needs_info") or []
                        ],
                        "company_stage": st.stage,
                        "in_trash": st.trashed,
                        "budget_eur": (fields.get("budget_eur") or {}).get("value"),
                        **{k: v for k, v in self._feed(n).items() if k != "budget_eur"},
                    }
                )
        finally:
            tr.close()
        counts = {
            k: sum(r["outcome"] == k for r in rows) for k in ("discarded", "candidate", "question")
        }
        return {"company_id": company, "count": len(rows), "by_outcome": counts, "tenders": rows}

    def get_tender(self, tender: str, company_id: str | None = None) -> dict[str, Any]:
        company = self._company(company_id)
        a = self._analysis(tender)
        n = Path(a["entry_id"]).name if a.get("entry_id") else tender
        o = a["outcome"]
        keys = {c.get("fact_key") for c in o.get("cons") or [] if isinstance(c, dict)}
        ks: KnowledgeStore = open_knowledge(self.cfg, load_profile(self.cfg.rules.profile_path))
        facts = {}
        try:
            for k in sorted(x for x in keys if x):
                f = ks.fact(company, k)
                if f is not None:
                    facts[k] = {"value": f.value, "complete": f.status == "complete"}
        finally:
            ks.close()

        def against(r: Any) -> dict[str, Any]:
            if isinstance(r, str):
                return {"reason": r, "basis": "valoración del modelo", "citation": UNVERIFIED}
            proven = bool(r.get("proven"))
            return {
                "reason": r.get("reason"),
                "basis": (
                    "comprobado por código: la cláusula y el dato de la empresa"
                    if proven
                    else "valoración del modelo"
                ),
                "citation": self._cite(r.get("citation")) or UNVERIFIED,
                "company_fact": r.get("fact_key"),
            }

        requirements, dropped = [], 0
        for r in a.get("requirements") or []:
            name = str(r.get("name"))
            cite = self._served(name, r.get("citation"))
            dropped += cite is None and r.get("citation") is not None
            verdict = r.get("verdict")
            if verdict == "fail" and cite is None:  # never a "no cumple" without its clause
                verdict = "open"
            requirements.append(
                {
                    "requirement": name.removeprefix("certification ").replace("_", " "),
                    "result": VERDICTS.get(str(verdict), str(verdict)),
                    "detail": r.get("reason"),
                    "citation": cite or UNVERIFIED,
                }
            )

        fields: dict[str, Any] = {}
        for k, v in (a.get("fields") or {}).items():
            if v.get("check") == "verified":
                fields[k] = {"value": v.get("value"), "citation": self._cite(v.get("citation"))}
            elif v.get("check") == "explicit_none":
                fields[k] = {
                    "value": "el pliego dice que no se exige",
                    "citation": self._cite(v.get("citation")),
                }
            else:  # not found, or a quote that did not check: nothing is served as a fact
                fields[k] = {"value": None, "citation": "no encontrado en los pliegos"}

        rules = next(
            (e.get("rules") for e in a.get("events", []) if e.get("node") == "screen"), None
        )
        docs = self._pliegos(n)
        out: dict[str, Any] = {
            "tender": n,
            "title": a["title"],
            "company_id": company,
            **self._feed(n),
            "outcome": self._status(o),
            "decision": {
                "verdict": o.get("decision"),
                "basis": self._basis(o),
                "reason": o.get("reason"),
                "citation": self._cite(o.get("citation")) or UNVERIFIED,
                "for": [r if isinstance(r, str) else r.get("reason") for r in o.get("pros") or []],
                "against": [against(r) for r in o.get("cons") or []],
                "needs_from_company": [
                    {"topic": x.get("key"), "why": x.get("why")}
                    if isinstance(x, dict)
                    else {"topic": x}
                    for x in o.get("needs_info") or []
                ],
            },
            "notice_rules": {
                k: RULES.get(str(v), str(v)) for k, v in (rules or {}).items() if k != "status"
            },
            "requirements": requirements,
            "fields": fields,
            "company_facts_used": facts,
            "pliegos": sorted(p.name for p in docs.glob("*.pdf")) if docs.is_dir() else [],
        }
        if self.debug:
            out["debug"] = {
                "decided_by": o.get("by"),
                "route": o.get("route"),
                "confidence": o.get("confidence"),
                "raw_citation": o.get("citation"),
                "field_checks": {k: v.get("check") for k, v in (a.get("fields") or {}).items()},
                "requirements_raw": a.get("requirements"),
                "citations_dropped": dropped,
                "analysis_cost_usd": round(
                    sum(float(c.get("usd") or 0) for c in a.get("calls", [])), 5
                ),
            }
        return out

    async def _index(self, number: str) -> HybridIndex:
        if number in self._indexes:
            return self._indexes[number]
        docs = sorted(self._pliegos(number).glob("*.pdf")) if self._pliegos(number).is_dir() else []
        if not docs:
            raise ToolInputError(f"no pliegos downloaded for tender {number!r}")
        chunks: list[Chunk] = []
        for path in docs:
            pages = await asyncio.to_thread(read_pdf, path)
            chunks += chunk_pages(path.stem, pages, self.cfg.analysis.chunk_max_chars)
        if not chunks:
            raise ToolInputError(f"the pliegos of {number!r} have no text (scanned?)")
        if self.embedder is None:
            self.embedder = build_embedder(self.cfg.llm.get("embeddings"), self.calls)
        index = await HybridIndex.build(chunks, self.embedder)
        self._indexes[number] = index
        return index

    async def search_pliego(self, tender: str, query: str, k: int = 5) -> dict[str, Any]:
        query = query.strip()
        if not query:
            raise ToolInputError("query is empty")
        k = max(1, min(k, 10))
        n = tender.strip().rsplit("/", 1)[-1]
        if not n.isdigit():
            raise ToolInputError(f"tender must be a PLACSP number, got {tender!r}")
        try:
            budget.check(SEARCH_PLAN_USD, self.ledger)  # refuses past the cap
        except budget.BudgetExceeded as e:
            raise ToolInputError(f"search refused, the API budget is spent: {e}") from e
        first = len(self.calls)
        try:
            index = await self._index(n)
            if self.rerank and self.reranker is None and self.cfg.llm.get("rerank") is not None:
                self.reranker = build_reranker(self.cfg.llm.get("rerank"), self.calls)
        except MissingSecretError as e:
            raise ToolInputError(f"search is not configured on this server: {e}") from e
        reranker = self.reranker if self.rerank else None
        if reranker is None:
            hits = await index.search(query, k)
        else:
            pool = await index.search(query, self.cfg.analysis.rerank_candidates)
            order = await reranker.rerank(query, [h.chunk.indexed for h in pool])
            hits = [pool[j] for j in order[:k]]
        spent = budget.record(self.calls[first:], run_id=f"mcp-search-{n}", ledger=self.ledger)
        out: dict[str, Any] = {
            "tender": n,
            "query": query,
            "passages": [
                {
                    "document": h.chunk.doc,
                    "pages": list(h.chunk.pages),
                    "section": h.chunk.section,
                    "text": h.chunk.text,
                }
                for h in hits
            ],
            "note": (
                "Passages as written in the pliego, the most relevant first; not a decision. "
                "Cite document and page; if none answers the question, say the pliegos do not "
                "seem to say it."
            ),
        }
        if self.debug:
            out["debug"] = {
                "found_by": [
                    [
                        name
                        for name, rank in (("bm25", h.bm25_rank), ("embedding", h.dense_rank))
                        if rank is not None and rank <= self.cfg.analysis.rerank_candidates
                    ]
                    for h in hits
                ],
                "reranked": reranker is not None,
                "cost_usd": float(spent),
            }
        return out


def build_server(lic: Licita) -> MCPServer:
    server = MCPServer("licita", instructions=INSTRUCTIONS, version="0.2.0")
    read_only = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)

    @server.tool(
        title="List the analysed tenders",
        annotations=read_only,
        description=(
            "The tenders Licita has analysed for the company, with the outcome of each: "
            "'discarded' (a cited no-go), 'candidate' (a go, or a no-go without proof) or "
            "'question' (Licita needs a fact from the company). Each row has the title, "
            "buyer, budget, deadline, the one-line reason and what the company did with it "
            "(stage, trash). Use it first to find a tender's number; filter by outcome to "
            "answer 'what fits us?' (candidate) or 'what was thrown away and why?' (discarded)."
        ),
    )
    def list_tenders(
        outcome: Outcome | None = None, company_id: str | None = None
    ) -> dict[str, Any]:
        return lic.list_tenders(outcome, company_id)

    @server.tool(
        title="One tender, with its cited decision",
        annotations=read_only,
        description=(
            "Everything Licita decided about one tender (its PLACSP number, e.g. '20958050'): "
            "the go / no-go with its reasons against and for, each with its citation "
            "(document, page, quoted text) and its basis (checked by code, or the model's "
            "judgement); the notice rules; the requirement checks against the company (cumple / "
            "no cumple / por valorar); the fields read from the pliegos (budget, deadline, "
            "solvency, award criteria...) with their citations; and the company facts the "
            "decision used. Anything marked 'sin cláusula verificada' or 'no encontrado' is not "
            "established: say so. Use it to explain why a tender is or is not a fit."
        ),
    )
    def get_tender(tender: str, company_id: str | None = None) -> dict[str, Any]:
        return lic.get_tender(tender, company_id)

    @server.tool(
        title="Search a tender's pliegos",
        annotations=ToolAnnotations(
            read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        ),
        description=(
            "Searches the documents (pliegos) of one tender for what no extracted field "
            "answers: a certification, a penalty, the team, a technology, a schedule, a "
            "condition. Hybrid search (keywords + meaning, then reranked) over the PDFs; "
            "returns the k best passages as written, with document and page. Ask in Spanish, "
            "as the pliego would say it (e.g. 'certificación ISO 27001 exigida', "
            "'penalidades por incumplimiento'). One search costs a fraction of a cent."
        ),
    )
    async def search_pliego(tender: str, query: str, k: int = 5) -> dict[str, Any]:
        return await lic.search_pliego(tender, query, k)

    return server


def main(cfg: AppConfig | None = None) -> None:
    from licita.env import load_env

    load_env()
    debug = os.environ.get("LICITA_MCP_DEBUG") == "1"
    build_server(Licita(cfg or load_config(), debug=debug)).run("stdio")
