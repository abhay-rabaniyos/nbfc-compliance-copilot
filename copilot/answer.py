"""Resolve source IDs and enforce the demo's fee-table rules."""
from dataclasses import asdict
import re
from time import perf_counter

from .retrieval import retrieve
from .tracing import elapsed

REFUSAL = "I could not find this in the approved documents. Please contact the compliance team."
MIN_RERANK_SCORE = -2.5
RERANK_CANDIDATE_MARGIN = 5.0
FINSERVE_OVERVIEW = re.compile(
    r"(?:(?:what|who) (?:is|are) |(?:tell me about|describe|explain) )(?:(?:the|a) )?"
    r"(?:fin\s*serve|finserev)(?: capital)?[?.!]*", re.I
)
OVERVIEW_SECTION = "7.2 FinServe Capital overview"
FEE_QUESTION = re.compile(r"\bprocessing fee\b", re.I)
PRINCIPAL = re.compile(
    r"\bpersonal loan(?:\s+(?:amount|principal))?\s+(?:of\s+|for\s+)?"
    r"(?:(?:₹|INR|Rs\.?)\s*)?(\d{1,3}(?:,\d{3})+|\d+)(?![\d,]|\.\d)", re.I
)
BAND = re.compile(
    r"(?im)^(?:Up to ([\d,]+) inclusive|Above ([\d,]+) through ([\d,]+) inclusive)"
    r" *\| *([\d,]+) *$"
)


def number(value):
    return int(value.replace(",", ""))


def requested_principal(question):
    if not FEE_QUESTION.search(question):
        return None
    amounts = PRINCIPAL.findall(question)
    if len(amounts) != 1:
        return None
    return number(amounts[0])


def fee_answer(principal, hits):
    if principal is None:
        return None
    for passage, _ in hits:
        if passage.document not in {"fees", "fees-archive"}:
            continue
        for match in BAND.finditer(passage.text):
            upper_only, lower, upper, fee = match.groups()
            if (number(lower) if lower else 0) < principal <= number(upper or upper_only):
                return f"The processing fee is INR {fee} before applicable taxes.", passage, match[0]
    return None


def answer(question, passages, model=None, archive=False, *, strategy=None, reranker=None,
           encoder=None, trace=None):
    start = perf_counter()
    overview_requested = bool(FINSERVE_OVERVIEW.fullmatch(" ".join(question.split())))
    if overview_requested:
        overview = [p for p in passages if p.document == "msme" and p.section == OVERVIEW_SECTION]
        hits = retrieve("FinServe Capital overview", overview, archive=archive, strategy="keyword")
    else:
        hits = retrieve(question, passages, encoder or model, archive,
                        strategy=strategy, reranker=reranker)
    timing = {"retrieval_ms": elapsed(start), "generation_ms": 0}
    candidates = []
    selected = []
    usage = None
    claims = []
    principal = requested_principal(question)
    fee = fee_answer(principal, hits)
    if overview_requested and hits:
        passage = hits[0][0]
        claims.append((passage.text, passage, passage.text))
    elif fee:
        claims.append(fee)
    elif model is not None and hits and principal is None:
        candidate_hits = hits
        if reranker is not None:
            top_score = hits[0][1]
            candidate_hits = [entry for entry in hits if top_score >= MIN_RERANK_SCORE
                              and entry[1] >= top_score - RERANK_CANDIDATE_MARGIN]
        candidates = [passage for passage, _ in candidate_hits]
        if candidates:
            generation_start = perf_counter()
            selected = model.ask(question, candidates)
            usage = getattr(model, "last_usage", None)
            timing["generation_ms"] = elapsed(generation_start)
        seen_quotes = set()
        for claim in selected:
            if not isinstance(claim, dict):
                continue
            index = claim.get("source")
            quote = claim.get("quote")
            if type(index) is not int or not 1 <= index <= len(candidates):
                continue
            if not isinstance(quote, str):
                continue
            quote = quote.strip()
            passage = candidates[index - 1]
            if len(quote) >= 8 and quote in passage.text and (index, quote) not in seen_quotes:
                claims.append((quote, passage, quote))
                seen_quotes.add((index, quote))
    result = {
        "answer": " ".join(f"{statement} [{i}]" for i, (statement, _, _) in enumerate(claims, 1))
        or REFUSAL,
        "citations": [{**asdict(passage), "quote": quote} for _, passage, quote in claims],
        "retrieval": [{"id": p.id, "score": round(score, 6)} for p, score in hits],
    }
    if trace is not None:
        trace.update({
            "timing": {**timing, "answer_ms": elapsed(start)},
            "ranked": [
                {"id": passage.id, "document": passage.document, "title": passage.title,
                 "page": passage.page, "section": passage.section, "score": round(score, 6)}
                for passage, score in hits
            ],
            "sent": [passage.id for passage in candidates],
            "cited": [citation["id"] for citation in result["citations"]],
            "model_selections": len(selected),
            "path": ("document_overview" if overview_requested and claims else
                     "fee_table" if fee else "model" if candidates else "no_generation"),
            "refused": not claims,
            "usage": usage,
        })
    return result
