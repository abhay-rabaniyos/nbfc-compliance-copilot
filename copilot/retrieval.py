"""Rank eligible passages using BM25 and optional local embeddings."""
from collections import Counter
import math
import re

STOP = set("a an the is are for of in to what which how and with on does i my it was do me".split())


def tokens(text):
    return [word for word in re.findall(r"[a-z]+|\d+(?:,\d{3})*", text.lower())
            if word not in STOP]


def bm25(question, passages):
    terms = sorted(set(tokens(question)))
    documents = [tokens(passage.section + " " + passage.text) for passage in passages]
    average = sum(map(len, documents)) / max(1, len(documents)) or 1
    frequencies = [Counter(words) for words in documents]
    idf = {
        term: math.log(1 + (len(documents) - count + 0.5) / (count + 0.5))
        for term in terms
        for count in [sum(term in counts for counts in frequencies)]
    }
    scored = []
    for passage, words, counts in zip(passages, documents, frequencies, strict=True):
        norm = 1.5 * (0.25 + 0.75 * len(words) / average)
        score = sum(idf[term] * counts[term] * 2.5 / (counts[term] + norm)
                    for term in terms if counts[term])
        if score > 0:
            scored.append((passage, score))
    return sorted(scored, key=lambda hit: -hit[1])


def retrieve(question, passages, archive=False, limit=6):
    status = "superseded" if archive else "active"
    return bm25(question, [p for p in passages if p.status == status])[:limit]
