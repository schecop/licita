"""A reranker: re-orders the hybrid search's candidates by how well each answers one query.

    candidates = hybrid.search(query, k=n_candidates)        # cheap, broad: BM25 + embeddings
    shown      = rerank(instruction, candidates)[:k]          # one model reads query and passage

BM25 and embeddings score query and passage separately; a reranker reads them together, so it
can tell "the bidder must hold ISO 27001" from "ISO 27001 scores 5 points", which share every
keyword. Voyage's rerank-2.5 is multilingual and follows instructions in the query
(docs.voyageai.com/docs/reranker).

Results are cached in SQLite by model, query and the candidates' texts: a retrieval eval or a
re-analysis never pays twice for the same ranking.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Protocol

import httpx

from licita.llm.http import post_json
from licita.llm.metered import MTOK, Call

CACHE = Path("data/rerank.db")


class Reranker(Protocol):
    model: str

    async def rerank(self, query: str, documents: Sequence[str]) -> list[int]:
        """Indices of `documents`, best first."""
        ...


class VoyageReranker:
    """POST https://api.voyageai.com/v1/rerank {query, documents, model} -> data[{index,
    relevance_score}], sorted by relevance. Tokens billed: query tokens x documents + all
    document tokens."""

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        usd_per_mtok: Decimal,
        base_url: str = "https://api.voyageai.com/v1",
        cache_path: Path = CACHE,
        client: httpx.AsyncClient | None = None,
        calls: list[Call] | None = None,
    ) -> None:
        self.model = model
        self.provider = "voyage"
        self._price = usd_per_mtok
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(cache_path)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS rankings (model TEXT, sha TEXT, ranking TEXT, "
            "PRIMARY KEY (model, sha))"
        )
        self._client = client or httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx.Timeout(60.0),
        )
        # may be the analysis's shared list, so embeddings and reranking count in its cost
        self.calls: list[Call] = calls if calls is not None else []

    @staticmethod
    def _key(query: str, documents: Sequence[str]) -> str:
        h = hashlib.sha256(query.encode("utf-8"))
        for d in documents:
            h.update(b"\x00" + d.encode("utf-8"))
        return h.hexdigest()

    async def rerank(self, query: str, documents: Sequence[str]) -> list[int]:
        if not documents:
            return []
        sha = self._key(query, documents)
        row = self._db.execute(
            "SELECT ranking FROM rankings WHERE model = ? AND sha = ?", (self.model, sha)
        ).fetchone()
        if row:
            return list(json.loads(row[0]))
        start = time.time_ns()
        body, latency = await post_json(
            self._client,
            "/rerank",
            {"model": self.model, "query": query, "documents": list(documents)},
        )
        results = body.get("data") or body.get("results") or []
        ranking = [
            int(r["index"]) for r in sorted(results, key=lambda r: -float(r["relevance_score"]))
        ]
        usage = body.get("usage") or {}
        n_tokens = int(usage.get("total_tokens") or body.get("total_tokens") or 0)
        self.calls.append(
            Call(
                "rerank",
                self.provider,
                self.model,
                n_tokens,
                0,
                Decimal(n_tokens) * self._price / MTOK,
                latency,
                "end",
                start_ns=start,
                end_ns=time.time_ns(),
                input=f"{len(documents)} candidates",
            )
        )
        self._db.execute(
            "INSERT OR REPLACE INTO rankings VALUES (?, ?, ?)",
            (self.model, sha, json.dumps(ranking)),
        )
        self._db.commit()
        return ranking

    async def aclose(self) -> None:
        await self._client.aclose()
        self._db.close()
