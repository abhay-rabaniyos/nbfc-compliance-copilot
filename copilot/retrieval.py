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


def fuse(*rankings):
    scores = Counter()
    by_id = {}
    for ranking in rankings:
        for rank, (passage, _) in enumerate(ranking, 1):
            scores[passage.id] += 1 / (60 + rank)
            by_id[passage.id] = passage
    return [(by_id[key], score) for key, score in scores.most_common()]


def cosine(left, right):
    return math.fsum(a * b for a, b in zip(left, right, strict=True)) / (
        math.hypot(*left) * math.hypot(*right) or 1
    )


def retrieve(question, passages, model=None, archive=False, limit=6, *,
             strategy=None, reranker=None):
    strategy = strategy or ("hybrid" if model is not None else "keyword")
    eligible = [p for p in passages if p.status == ("superseded" if archive else "active")]
    if not eligible:
        return []
    shortlist_size = max(25, limit)
    rankings = []
    if strategy in {"keyword", "hybrid"}:
        rankings.append(bm25(question, eligible)[:shortlist_size])
    if strategy in {"vector", "hybrid"}:
        if model is None:
            raise ValueError(f"{strategy} retrieval requires a local embedding model.")
        query_vector = model.embed([question])[0]
        vectors = model.passage_vectors(eligible)
        semantic = sorted(
            ((passage, cosine(query_vector, vector))
             for passage, vector in zip(eligible, vectors, strict=True)),
            key=lambda hit: -hit[1],
        )
        rankings.append(semantic[:shortlist_size])
    if not rankings:
        raise ValueError(f"Unknown retrieval strategy: {strategy}")
    shortlist = (fuse(*rankings) if len(rankings) > 1 else rankings[0])[:shortlist_size]
    return (reranker(question, shortlist) if reranker else shortlist)[:limit]
