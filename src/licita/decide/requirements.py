"""Solvency the company plainly fails: decided by code from cited fields, before any model.

Only fields whose quote was verified can produce a code no-go (a no-go must cite its clause).
Each check answers pass, fail or open; "open" goes to the decision model with the field.

Solvency comes as the pliego states it (ADR-0003): requirements, all mandatory, each with the
alternatives the bidder may choose from ("o bien ..."), every criterion of a kind, with a fixed
amount, an amount relative to the contract, or no amount (`licita.extract.solvency` reads it,
old flat analyses included). The first nine real pliegos used all of these: "≥ 90.000
euros", "1,5 veces el valor anual medio", "igual o superior al valor estimado", a professional
liability insurance of 75.000 €, a positive net worth, a list of works with no amount.

- A relative amount is computed from the feed (valor estimado, presupuesto: checked against the
  PLACSP pages in the golden set). The annual value is the valor estimado over the maximum
  duration with extensions (`max_duration_months`), as the valor estimado itself includes them.
- Economic: turnover, insurance and net worth are compared with the profile; anything else is
  open. Technical: similar services fail only if even the company's 3-year total is below the
  amount (an annual amount in the best year may still be met); every other kind is open. With
  the company's projects known (track_record.projects, via `licita.profile.live_profile`), the
  amount is read from their sums by year (`_similar`).
- Within a requirement, alternatives: one computable pass passes; fail only if every one is
  computable and fails. Across requirements: one fail fails; all pass, pass; else open. A false
  code no-go is the worst error here, so anything unclear is open.
- ENS (Esquema Nacional de Seguridad) is compared by category, BÁSICA < MEDIA < ALTA, against the
  profile's `ens_level`; open if the pliego names no category. It is checked before the number
  match, because "ENS (RD 311/2022)" carries a number that is not a certification's.
- Other certifications with a number (ISO 9001, ISO/IEC 27001) are matched by that number; without
  one they are open.
- Each certification cites its own line (`cert_citation`): the `certifications` field is a list
  with one citation, its first item's, and until 26 Nov every certification check carried it, so
  a code no-go on ISO 45001 quoted the ENS sentence (FAILURES.md). The line is looked for in the
  cited chunk (a block, with small-to-big); a certification whose line is not there has no
  citation, and its fail is open: a no-go never discards without the clause that names it.
- Classification: only `required` is a requirement (open, since the company has none); the
  extraction tells it from `alternative`, the usual case for services (23 Nov).

`unestablished` is the other half: every pliego states (or explicitly waives) its economic and
technical solvency, so if either did not come out usable (not found, uncited, a quote that did
not check, a cut answer), nothing was compared and the tender goes to review by code. Without it
a model's "go" with high confidence would be auto-accepted over solvency nobody checked.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from licita.documents.chunk import Chunk
from licita.extract.citations import Citation, FieldResult
from licita.extract.solvency import classification_status, classification_text, requirements_of
from licita.placsp.feed import Tender
from licita.profile import CompanyProfile, Solvency
from licita.retrieval.text import fold

Verdict = Literal["pass", "fail", "open"]
SOLVENCY_FIELDS = ("economic_solvency", "technical_solvency")
ENS_LEVELS = {"basica": 1, "basico": 1, "media": 2, "medio": 2, "alta": 3, "alto": 3}


@dataclass(frozen=True)
class Requirement:
    name: str
    verdict: Verdict
    reason: str
    citation: Citation | None


def _eur(v: Decimal) -> str:
    return f"€{v:,.0f}"


def _dec(v: Any) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        return Decimal(str(v))
    except InvalidOperation:
        return None


def _months(fields: Mapping[str, FieldResult]) -> Decimal | None:
    f = fields.get("max_duration_months")
    m = _dec(f.value) if f and f.check == "verified" else None
    return m if m and m > 0 else None


def threshold(
    c: Mapping[str, Any], tender: Tender | None, months: Decimal | None
) -> tuple[Decimal | None, str]:
    """The amount a criterion asks for, and how it was obtained; None if it cannot be computed."""
    if (amount := _dec(c.get("amount_eur"))) is not None:
        return amount, _eur(amount)
    multiple, base = _dec(c.get("multiple")), c.get("base")
    if multiple is None or base is None:
        return None, "no amount"
    value = None
    if tender is not None and base == "estimated_value":
        value = tender.estimated_value_eur
    elif tender is not None and base == "budget":
        value = tender.budget_eur
    elif tender is not None and base == "annual_value" and tender.estimated_value_eur:
        if months is None:
            return None, f"{multiple} x annual value (duration with extensions unknown)"
        value = tender.estimated_value_eur * 12 / months
    if value is None:
        return None, f"{multiple} x {base} (unknown)"
    need = (multiple * value).quantize(Decimal("0.01"))
    return need, f"{_eur(need)} ({multiple} x {base} {_eur(value)})"


def _criterion(
    group: str, c: Mapping[str, Any], s: Solvency, tender: Tender | None, months: Decimal | None
) -> tuple[Verdict, str]:
    kind = str(c.get("kind") or "other")
    need, how = threshold(c, tender, months)
    have: Decimal | None = None
    if group == "economic":
        if kind == "net_worth" and need is None and c.get("multiple") is None:
            need, how = Decimal(0), "positive"
        have = {
            "turnover": s.annual_turnover_eur,
            "insurance": s.professional_liability_insurance_eur,
            "net_worth": s.net_worth_eur,
        }.get(kind)
        if kind in ("turnover", "insurance", "net_worth") and need is not None and have is not None:
            ok = have > need if kind == "net_worth" else have >= need
            return ("pass" if ok else "fail"), f"{kind} {how}: company {_eur(have)}"
        return "open", f"{kind} {how}"
    if kind == "similar_services" and need is not None:
        return _similar(need, how, s)
    return "open", f"{kind} {how}"


def _similar(need: Decimal, how: str, s: Solvency) -> tuple[Verdict, str]:
    """Similar services, by amount only. Pliegos ask either the best year or the 3-year total,
    and the extraction does not say which; the best year never exceeds the total, so:
    - the best year reaches it: the amount is met under either reading;
    - even the 3-year total falls short: failed under either reading (the only code no-go);
    - in between: open (it depends on the reading).
    The amount counts every project the company listed: whether those are "similar" as this
    pliego defines it is the decision model's call, from the projects it sees. Always open at
    best, never pass: a pass here would hide that judgement."""
    by_year = s.similar_by_year_eur
    if not by_year:
        have = s.similar_contracts_last_3y_eur
        if have < need:
            return "fail", f"similar services {how}: company's 3-year total {_eur(have)}"
        return "open", f"similar services {how}: company's 3-year total {_eur(have)}, one year?"
    year, best = max(by_year.items(), key=lambda kv: kv[1])
    total = sum(by_year.values(), Decimal(0))
    years = ", ".join(f"{y} {_eur(v)}" for y, v in sorted(by_year.items(), reverse=True))
    if best >= need:
        return "open", (
            f"similar services {how}: amount met (best year {year} {_eur(best)}, every project "
            f"counted; by year: {years}); whether those projects are similar as the pliego "
            "defines it is to judge"
        )
    if total < need and s.projects_complete:
        return "fail", f"similar services {how}: company's 3-year total {_eur(total)} ({years})"
    return "open", (
        f"similar services {how}: best year {year} {_eur(best)} short, 3-year total "
        f"{_eur(total)}: depends on whether the pliego asks the best year or the total"
    )


def _combine(verdicts: Sequence[Verdict], any_of: bool) -> Verdict:
    if not verdicts:
        return "open"
    if any_of:
        if "pass" in verdicts:
            return "pass"
        return "fail" if all(v == "fail" for v in verdicts) else "open"
    if "fail" in verdicts:
        return "fail"
    return "pass" if all(v == "pass" for v in verdicts) else "open"


def _solvency(
    group: str, f: FieldResult, s: Solvency, tender: Tender | None, months: Decimal | None
) -> Requirement:
    name = f"{group}_solvency"
    if f.check == "explicit_none":
        return Requirement(name, "pass", "the pliego requires none", f.citation)
    verdicts, reasons = [], []
    for alternatives in requirements_of(f.value):
        results = [_criterion(group, c, s, tender, months) for c in alternatives]
        verdicts.append(_combine([v for v, _ in results], any_of=True))
        text = " OR ".join(f"{r} [{v}]" for v, r in results)
        reasons.append(f"({text})" if len(results) > 1 else text)
    verdict = _combine(verdicts, any_of=False)
    return Requirement(name, verdict, "; ".join(reasons) or "no criteria listed", f.citation)


def _numbers(cert: str) -> set[str]:
    return set(re.findall(r"\d{4,5}", cert))


def _is_ens(cert: str) -> bool:
    folded = fold(cert)
    return "esquema nacional de seguridad" in folded or bool(re.search(r"\bens\b", folded))


def _ens_level(text: str | None) -> int | None:
    levels = [ENS_LEVELS[w] for w in re.findall(r"\w+", fold(text or "")) if w in ENS_LEVELS]
    return max(levels) if levels else None


# a certification's identifier in a line: "62443-3-3" is not "62443-4-1" (for the citation only;
# the held/not-held match stays on the 4-5 digit number, `_numbers`)
_IDS = re.compile(r"\d{4,5}(?:-\d+)*")
# words that name no certification in particular
_WEAK = {
    "certificacion", "certificaciones", "certificado", "certificados", "nivel", "categoria",
    "minimo", "como", "sistema", "gestion", "coordinada", "por", "del", "los", "las", "con",
    "para", "una", "que", "conformidad", "vigor",
}  # fmt: skip
# a line that asks for something, preferred over one that only mentions the certification
_ASKS = re.compile(r"certific|acredit|posesion|exig|dispon|deber|requisit")
QUOTE_MAX = 400
# list markers as pymupdf reads Word's: an upper-level bullet, and the second level, where Word
# writes a lowercase "o" (read as "or", it turns a cumulative list into alternatives: 27 Nov)
_BULLET = re.compile(r"[▪■•●·➢►✓]\s+")
_SUB = re.compile(r"(?:o\s+(?=[A-ZÁÉÍÓÚÑ0-9])|[◦–\-]\s+)")  # noqa: RUF001


def _unmarked(piece: str) -> str:
    """The piece without its list marker (still verbatim: a suffix of it)."""
    m = _BULLET.match(piece) or _SUB.match(piece)
    return piece[m.end() :] if m else piece


def _names(piece: str, cert: str) -> bool:
    """Does this line name this certification?"""
    f = fold(piece)
    if _is_ens(cert):
        return "esquema nacional de seguridad" in f or bool(re.search(r"\bens\b", f))
    ids = set(_IDS.findall(cert))
    if ids:
        return ids <= set(_IDS.findall(f))
    words = [w for w in re.findall(r"[a-z0-9]+", fold(cert)) if len(w) >= 3 and w not in _WEAK]
    found = sum(bool(re.search(rf"\b{re.escape(w)}\b", f)) for w in words)
    return bool(words) and found >= max(min(2, len(words)), (len(words) + 1) // 2)


def names_certification(quote: str, cert: str) -> bool:
    """Does this quote name this certification? The check a served citation must pass
    (`licita.mcp_server`, `scripts/requirements_replay.py`)."""
    return _names(quote, cert)


def _pieces(text: str) -> list[str]:
    """The lines and sentences of a chunk, verbatim (a quote must be a part of the chunk)."""
    out = []
    for p in re.split(r"\n+|(?<=[.;])\s+(?=\S)", text):
        p = p.strip()
        if len(p) > QUOTE_MAX:  # a long sentence: its clause that names the certification
            out += [c.strip() for c in re.split(r"(?<=[,:])\s+", p) if c.strip()]
        if p:
            out.append(p)
    return out


def _cut(text: str, n: int = 160) -> str:
    """The start of a line, at a word boundary (a prefix, so still verbatim)."""
    return text if len(text) <= n else text[: text.rfind(" ", 0, n)].rstrip(" ,;:")


def cert_citation(
    cert: str, field: Citation | None, chunks: Mapping[str, Chunk] | None = None
) -> Citation | None:
    """The line of the cited chunk that names this certification, with its page; None if the
    chunk has no such line. Without the chunks, the field's own quote is the only text."""
    if field is None:
        return None
    chunk = (chunks or {}).get(field.chunk_id)
    text = chunk.text if chunk is not None else field.quote
    pieces = _pieces(text)
    naming = [i for i, p in enumerate(pieces) if _names(p, cert) and len(p) <= QUOTE_MAX]
    if not naming:
        return None
    asks = [i for i in naming if _ASKS.search(fold(pieces[i]))]
    i = (asks or naming)[0]  # in reading order: the first line that asks for it
    quote = _unmarked(pieces[i])
    # a list item: quoted under the line that asks for the list, so a reader sees the list is
    # required as a whole ("disponen de las siguientes certificaciones … Certificación de que el
    # SOC …"), and no marker is left to read as "or". A bare item ("ISO 45001.") needs it too.
    if not asks or re.match(r"o\s", pieces[i]):  # "o": the marker that reads as "or"
        before = [pieces[j] for j in range(i - 1, max(i - 10, -1), -1)]
        asking = [p for p in before if _ASKS.search(fold(p)) and not _SUB.match(p)]
        # the list's own heading is the nearest upper-level bullet ("▪ Certificaciones en
        # vigor ..."), not a later remark in the same paragraph
        lead = next((p for p in asking if _BULLET.match(p)), asking[0] if asking else None)
        if lead is not None:
            quote = f"{_cut(_unmarked(lead))} … {quote}"
    page = chunk.page_of(quote) if chunk is not None else field.page
    return Citation(field.chunk_id, field.doc, page, quote)


def _ens(cert: str, held: str | None, citation: Citation | None) -> Requirement:
    name, need, have = f"certification {cert}", _ens_level(cert), _ens_level(held)
    if need is None:
        return Requirement(name, "open", f"requires {cert}: no category named", citation)
    if have is not None and have >= need:
        return Requirement(name, "pass", f"requires {cert}: company is ENS {held}", citation)
    return Requirement(name, "fail", f"requires {cert}: company is ENS {held or 'none'}", citation)


def unestablished(fields: Mapping[str, FieldResult]) -> list[str]:
    """Solvency fields that did not come out usable, as "name (check)"."""
    out = []
    for name in SOLVENCY_FIELDS:
        f = fields.get(name)
        if f is None or not f.usable:
            out.append(f"{name} ({f.check if f else 'missing'})")
    return out


def check_requirements(
    fields: Mapping[str, FieldResult],
    p: CompanyProfile,
    tender: Tender | None = None,
    chunks: Mapping[str, Chunk] | None = None,
) -> list[Requirement]:
    s = p.solvency
    out: list[Requirement] = []
    months = _months(fields)
    for group in ("economic", "technical"):
        f = fields.get(f"{group}_solvency")
        if f and f.usable:
            out.append(_solvency(group, f, s, tender, months))

    certs = fields.get("certifications")
    if certs and certs.check == "verified" and certs.value:
        held = set().union(*(_numbers(c) for c in s.certifications))
        for cert in certs.value:
            name, numbers = f"certification {cert}", _numbers(str(cert))
            cite = cert_citation(str(cert), certs.citation, chunks)
            if _is_ens(str(cert)):
                r = _ens(str(cert), s.ens_level, cite)
            elif not numbers:
                r = Requirement(name, "open", f"requires {cert}", cite)
            elif numbers <= held:
                r = Requirement(name, "pass", f"requires {cert}: held", cite)
            else:
                r = Requirement(name, "fail", f"requires {cert}: not held", cite)
            if r.verdict == "fail" and cite is None:  # no clause names it: it cannot discard
                r = Requirement(name, "open", r.reason + " (no clause found that names it)", None)
            out.append(r)

    # only a required classification is a requirement: one accepted instead of solvency is not
    c = fields.get("classification")
    if (
        c
        and c.check == "verified"
        and classification_status(c.value) == "required"
        and s.classification is None
    ):
        out.append(
            Requirement(
                "classification",
                "open",
                f"asks classification {classification_text(c.value)}; company has none",
                c.citation,
            )
        )
    return out
