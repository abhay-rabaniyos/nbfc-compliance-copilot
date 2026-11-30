"""Turn a browser follow-up into a standalone retrieval query."""
import re

from .answer import requested_principal

MAX_QUESTION = 1000
MAX_HISTORY = 4
AMOUNT_FOLLOWUP = re.compile(
    r"^(?:and\s+|what\s+about\s+)?(?:for\s+)?(?:a\s+loan\s+of\s+)?"
    r"(?:(?:₹|INR|Rs\.?)\s*)?(\d{1,3}(?:,\d{3})+|\d+)\s*\??$", re.IGNORECASE
)


def standalone_question(question, history, model):
    if not history:
        return question
    amount = AMOUNT_FOLLOWUP.fullmatch(question)
    if amount and requested_principal(history[-1]) is not None:
        return f"What is the processing fee for a personal loan of INR {amount[1]}?"
    rewritten = model.rewrite(question, history[-MAX_HISTORY:]).strip()
    return rewritten if 0 < len(rewritten) <= MAX_QUESTION else question
