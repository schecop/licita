"""How many tokens is each labelled tender's whole pliego? Free: Anthropic's count_tokens endpoint.

    uv run python scripts/count_full_context.py

The question behind it (audit, 22 Nov): retrieval misses ~17% of labelled fields before the model
reads anything. If a tender's whole cleaned text fits in one prompt, the extraction can read all of
it, cached once and reused by the five field groups, and retrieval stops being a ceiling. Claude
Haiku 5.5 bills 5x per token above 100K prompt tokens, so 100K is the line that matters, not the
1M context window.

The text is the same chunks the pipeline cites, without overlap, each with its id, so the
citation check works unchanged. Token counting is free (rate-limited), so no Metered, no budget.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx

from licita.config import load_config
from licita.documents.chunk import chunk_pages
from licita.documents.pdf import read_pdf
from licita.documents.source import local_documents
from licita.env import load_env, require
from licita.evals.labels import load_labels
from licita.llm.anthropic import API_VERSION

MODEL = "claude-haiku-5-5"
OUT = Path("runs/full_context_tokens.json")  # read by scripts/full_context_eval.py
PRICE_LINE = 100_000  # Haiku 5.5: $0.10/$0.50 up to here, $0.50/$2.50 beyond


def full_text(pliegos_dir: object, entry_id: str, max_chars: int) -> tuple[str, dict[str, int]]:
    """All chunks of all documents, no overlap, rendered as the model reads them; and the
    character count per document."""
    parts: list[str] = []
    sizes: dict[str, int] = {}
    for pdf in local_documents(pliegos_dir, entry_id):  # type: ignore[arg-type]
        rendered = [c.render() for c in chunk_pages(pdf.stem, read_pdf(pdf), max_chars, 0)]
        sizes[pdf.stem] = sum(len(r) for r in rendered)
        parts += rendered
    return "\n\n".join(parts), sizes


async def main() -> None:
    load_env()
    cfg = load_config()
    system = Path("prompts/extraction.md").read_text("utf-8")
    async with httpx.AsyncClient(
        base_url="https://api.anthropic.com",
        headers={"x-api-key": require("ANTHROPIC_API_KEY"), "anthropic-version": API_VERSION},
        timeout=60,
    ) as client:
        rows = []
        for label in load_labels():
            text, sizes = full_text(
                cfg.analysis.pliegos_dir, label.entry_id, cfg.analysis.chunk_max_chars
            )
            body = {
                "model": MODEL,
                "system": system,
                "messages": [{"role": "user", "content": text}],
            }
            r = await client.post("/v1/messages/count_tokens", json=body)
            r.raise_for_status()
            tokens = int(r.json()["input_tokens"])
            rows.append((label.number, label.split, tokens, sizes))
            await asyncio.sleep(0.5)
    print(f"{'tender':>10} {'split':8} {'tokens':>8}  documents (chars)")
    for number, split, tokens, sizes in sorted(rows, key=lambda r: r[2]):
        flag = "  > 100K" if tokens > PRICE_LINE else ""
        docs = ", ".join(f"{d[:28]} {n // 1000}k" for d, n in sizes.items())
        print(f"{number:>10} {split:8} {tokens:8,}{flag}  {docs}")
    fits = sum(t <= PRICE_LINE for _, _, t, _ in rows)
    print(f"\n{fits}/{len(rows)} tenders fit under {PRICE_LINE:,} tokens")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({n: t for n, _, t, _ in rows}, indent=1), "utf-8")
    print(f"saved to {OUT}")


if __name__ == "__main__":
    asyncio.run(main())
