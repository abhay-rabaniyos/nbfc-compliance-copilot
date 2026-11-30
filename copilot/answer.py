"""Resolve source IDs and enforce the demo's fee-table rules."""
from dataclasses import asdict
import re

from .retrieval import retrieve

REFUSAL = "I could not find this in the approved documents. Please contact the compliance team."
MIN_RERANK_SCORE = -2.5
RERANK_CANDIDATE_MARGIN = 5.0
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


def answer(question, passages, archive=False):
    hits = retrieve(question, passages, archive=archive)
    fee = fee_answer(requested_principal(question), hits)
    if fee is None:
        return {"answer": REFUSAL, "citations": []}
    message, passage, quote = fee
    return {"answer": message + " [1]", "citations": [{**asdict(passage), "quote": quote}]}
