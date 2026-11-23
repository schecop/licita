"""Embeddings behind one small interface, so the model is a config choice (rule 7).

`HashingEmbedder` is not a real model: it hashes word tokens into a fixed-size vector. It is
deterministic, free and offline, so tests and the scripted pipeline run with no key; it behaves
like a bag-of-words, so with BM25 beside it the "hybrid" search was two lexical rankers (audit,
22 Nov). `APIEmbedder` calls a real model (OpenAI, Voyage), chosen by `llm.embeddings` in config.

Every vector a paid embedder computes is kept in a local SQLite cache, keyed by model and text:
a pliego is embedded once, whatever the number of runs, evals and retrieval variants after it.
"""

from __future__ import annotations

import hashlib
import sqlite3
import time
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Literal, Protocol

import httpx
import numpy as np
from numpy.typing import NDArray

from licita.llm.http import post_json
from licita.llm.metered import MTOK, Call
from licita.retrieval.text import tokens

Vectors = NDArray[np.float32]  # one row per text, L2-normalised
CACHE = Path("data/embeddings.db")


InputType = Literal["query", "document"]


class Embedder(Protocol):
    model: str

    async def embed(self, texts: Sequence[str], input_type: InputType = "document") -> Vectors:
        """`input_type`: what the texts are, for providers that encode queries and passages
        differently; the others ignore it."""
        ...


def normalise(m: Vectors) -> Vectors:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    return (m / np.where(norms == 0, 1, norms)).astype(np.float32)


class HashingEmbedder:
    def __init__(self, dims: int = 512) -> None:
        self.dims = dims
        self.model = f"hashing-{dims}"

    async def embed(self, texts: Sequence[str], input_type: InputType = "document") -> Vectors:
        m = np.zeros((len(texts), self.dims), dtype=np.float32)
        for row, text in enumerate(texts):
            for t in tokens(text):
                h = int.from_bytes(hashlib.blake2b(t.encode(), digest_size=8).digest(), "big")
                m[row, h % self.dims] += 1.0
        return normalise(m)


class VectorCache:
    """(model, sha256 of the text) -> float32 vector, in SQLite."""

    def __init__(self, path: Path = CACHE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS vectors (model TEXT, sha TEXT, vec BLOB, "
            "PRIMARY KEY (model, sha))"
        )

    @staticmethod
    def key(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def get(self, model: str, texts: Sequence[str]) -> dict[str, NDArray[np.float32]]:
        out: dict[str, NDArray[np.float32]] = {}
        shas = [self.key(t) for t in texts]
        for i in range(0, len(shas), 500):
            part = shas[i : i + 500]
            marks = ",".join("?" * len(part))
            rows = self.db.execute(
                f"SELECT sha, vec FROM vectors WHERE model = ? AND sha IN ({marks})",
                [model, *part],
            )
            out |= {sha: np.frombuffer(vec, dtype=np.float32) for sha, vec in rows}
        return out

    def put(self, model: str, items: Sequence[tuple[str, NDArray[np.float32]]]) -> None:
        self.db.executemany(
            "INSERT OR REPLACE INTO vectors VALUES (?, ?, ?)",
            [(model, sha, v.astype(np.float32).tobytes()) for sha, v in items],
        )
        self.db.commit()


class APIEmbedder:
    """POST {base}/embeddings (OpenAI and Voyage share the shape), in batches, only for texts
    not already cached.

    `input_types`: the provider encodes queries and passages differently when told which is
    which (Voyage `input_type: query | document`); vectors are cached per input type. Each request
    is recorded as a `Call` (role "embeddings", input tokens only), so the cost goes to the same
    ledger as the model calls."""

    BATCH = 128  # texts per request: a chunk is <= ~1,300 characters, far under the limits

    def __init__(
        self,
        *,
        provider: str,
        model: str,
        api_key: str,
        usd_per_mtok: Decimal,
        base_url: str,
        input_types: bool = False,
        cache: VectorCache | None = None,
        client: httpx.AsyncClient | None = None,
        calls: list[Call] | None = None,
    ) -> None:
        self.model = model
        self.provider = provider
        self._price = usd_per_mtok
        self._input_types = input_types
        self._cache = cache or VectorCache()
        self._client = client or httpx.AsyncClient(
            base_url=base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=httpx.Timeout(60.0),
        )
        # may be the analysis's shared list, so embeddings and reranking count in its cost
        self.calls: list[Call] = calls if calls is not None else []

    async def embed(self, texts: Sequence[str], input_type: InputType = "document") -> Vectors:
        if not texts:
            return np.zeros((0, 1), dtype=np.float32)
        key = f"{self.model}:{input_type}" if self._input_types else self.model
        known = self._cache.get(key, texts)
        todo = list(dict.fromkeys(t for t in texts if VectorCache.key(t) not in known))
        for i in range(0, len(todo), self.BATCH):
            batch = todo[i : i + self.BATCH]
            request: dict[str, object] = {"model": self.model, "input": batch}
            if self._input_types:
                request["input_type"] = input_type
            start = time.time_ns()
            body, latency = await post_json(self._client, "/embeddings", request)
            vectors = [
                np.asarray(d["embedding"], dtype=np.float32)
                for d in sorted(body["data"], key=lambda d: d["index"])
            ]
            usage = body.get("usage") or {}
            n_tokens = int(usage.get("prompt_tokens") or usage.get("total_tokens") or 0)
            self.calls.append(
                Call(
                    "embeddings",
                    self.provider,
                    self.model,
                    n_tokens,
                    0,
                    Decimal(n_tokens) * self._price / MTOK,
                    latency,
                    "end",
                    start_ns=start,
                    end_ns=time.time_ns(),
                    input=f"{len(batch)} texts ({input_type})",
                )
            )
            items = [(VectorCache.key(t), v) for t, v in zip(batch, vectors, strict=True)]
            self._cache.put(key, items)
            known |= dict(items)
        return normalise(np.stack([known[VectorCache.key(t)] for t in texts]))

    async def aclose(self) -> None:
        await self._client.aclose()
