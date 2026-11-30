"""Measure retrieval against labeled evidence locations and optionally check answers."""
import json
from collections import Counter
from dataclasses import asdict
from math import ceil
from time import perf_counter

from .answer import MIN_RERANK_SCORE, REFUSAL, RERANK_CANDIDATE_MARGIN, answer
from .retrieval import retrieve


def location(passage):
    return passage["document"], passage["page"], passage["section"]


def sources_for(case):
    if "sources" in case:
        return [location(source) for source in case["sources"]]
    if "source" in case:
        return [(case["source"], case["page"], case["section"])]
    return []


def answer_matches(case, response, expected_sources):
    if not expected_sources:
        return response["answer"] == REFUSAL and not response["citations"]
    if "expected_terms" in case:
        text = response["answer"].casefold()
        matches = all(term.casefold() in text for term in case["expected_terms"])
    else:
        matches = case["expected"].casefold() in response["answer"].casefold()
    cited = {location(citation) for citation in response["citations"]}
    return matches and cited == set(expected_sources)


def source_diagnostics(expected, ranked, sent, cited, path):
    result = []
    for source in expected:
        if source in cited:
            stage = "cited"
        elif source not in ranked:
            stage = "absent_from_ranked"
        elif source in sent:
            stage = "sent_but_not_cited"
        elif path == "fee_table":
            stage = "not_selected_by_fee_lookup"
        else:
            stage = "filtered_before_model"
        result.append({"location": source, "stage": stage})
    return result


def evaluate(path, passages, model, *, strategy=None, reranker=None, retrieval_only=False,
             encoder=None):
    cases = json.loads(path.read_text(encoding="utf-8"))
    locations = {passage.id: location(asdict(passage)) for passage in passages}
    results = []
    options = {"strategy": strategy, "reranker": reranker}
    for case in cases:
        question = case["question"]
        archive = case.get("archive", False)
        expected_sources = sources_for(case)
        start = perf_counter()
        trace = {}
        if retrieval_only:
            hits = retrieve(question, passages, encoder or model, archive, **options)
            ranked_locations = [locations[passage.id] for passage, _ in hits]
            response = None
        else:
            response = answer(question, passages, model, archive, encoder=encoder, trace=trace,
                              **options)
            ranked_locations = [locations[hit["id"]] for hit in response["retrieval"]]
        seconds = perf_counter() - start
        ranks = [
            ranked_locations.index(source) + 1 if source in ranked_locations else None
            for source in expected_sources
        ]
        cited = {location(citation) for citation in response["citations"]} if response else set()
        diagnostics = source_diagnostics(
            expected_sources, ranked_locations, {locations[key] for key in trace.get("sent", [])},
            cited, trace.get("path"),
        ) if response else []
        results.append({
            "question": question,
            "type": case.get("type"),
            "source_ranks": ranks,
            "passed": answer_matches(case, response, expected_sources) if response else None,
            "answer": response["answer"] if response else None,
            "seconds": round(seconds, 6),
            "expected_sources": diagnostics,
            "unexpected_citations": sorted(cited - set(expected_sources), key=str) if response else [],
        })
    retrieval_cases = [row["source_ranks"] for row in results if row["source_ranks"]]
    recalls = [sum(rank is not None and rank <= 5 for rank in ranks) / len(ranks)
               for ranks in retrieval_cases]
    multi_source = [ranks for ranks in retrieval_cases if len(ranks) > 1]
    reciprocal_ranks = [max((1 / rank for rank in ranks if rank is not None), default=0)
                        for ranks in retrieval_cases]
    durations = sorted(row["seconds"] for row in results)
    refusal_cases = [row for row in results if not row["source_ranks"]]
    return {
        "strategy": strategy or ("hybrid" if encoder or model else "keyword"),
        "reranked": reranker is not None,
        "mode": "retrieval" if retrieval_only else "answer",
        "chat_model": getattr(model, "chat_model", None),
        "embedding_model": getattr(encoder or model, "embedding_model", None)
        if strategy != "keyword" else None,
        "failed": None if retrieval_only else sum(not row["passed"] for row in results),
        "minimum_rerank_score": MIN_RERANK_SCORE if reranker and not retrieval_only else None,
        "rerank_candidate_margin": RERANK_CANDIDATE_MARGIN if reranker and not retrieval_only else None,
        "retrieval_cases": len(retrieval_cases),
        "recall_at_5": sum(recalls) / len(recalls) if recalls else None,
        "all_sources_at_3": sum(all(rank is not None and rank <= 3 for rank in ranks)
                                for ranks in multi_source) / len(multi_source)
        if multi_source else None,
        "mrr_at_6": sum(reciprocal_ranks) / len(reciprocal_ranks) if reciprocal_ranks else None,
        "refusal_accuracy": sum(row["passed"] for row in refusal_cases) / len(refusal_cases)
        if refusal_cases and not retrieval_only else None,
        "p95_seconds": durations[ceil(len(durations) * 0.95) - 1] if durations else None,
        "cases": results,
    }


def write_report(directory, reports):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "evaluation.json").write_text(
        json.dumps(reports, indent=2) + "\n", encoding="utf-8"
    )
    lines = [
        "# Starter corpus evaluation", "",
        "| Strategy | Mode | Reranked | Recall@5 | MRR@6 | All sources in top 3 | Answers passed | Refusal accuracy | p95 seconds |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for report in reports:
        values = [report[key] for key in (
            "strategy", "mode", "reranked", "recall_at_5", "mrr_at_6", "all_sources_at_3",
        )]
        if report["failed"] is None:
            values.append(None)
        else:
            count = len(report["cases"])
            values.append(f"{count - report['failed']}/{count}")
        values.extend((report["refusal_accuracy"], report["p95_seconds"]))
        display = ["—" if value is None else f"{value:.4f}" if isinstance(value, float)
                   else str(value) for value in values]
        lines.append("| " + " | ".join(display) + " |")
    for report in reports:
        multi = [case for case in report["cases"] if len(case["expected_sources"]) > 1]
        if not multi:
            continue
        stages = Counter(source["stage"] for case in multi for source in case["expected_sources"])
        lines.extend([
            "", f'## Multi-document diagnostics ({report["strategy"]})', "",
            f'- Exact checks passed: {sum(case["passed"] for case in multi)}/{len(multi)}',
            f'- Expected sources cited: {stages["cited"]}',
            f'- Expected sources absent from the ranked results: {stages["absent_from_ranked"]}',
            f'- Expected sources filtered before the model: {stages["filtered_before_model"]}',
            f'- Expected sources sent but missing from the citations: {stages["sent_but_not_cited"]}',
            f'- Cases with unexpected citations: {sum(bool(case["unexpected_citations"]) for case in multi)}',
        ])
    lines.extend(["", "Timings exclude source ingestion. First requests can include model and index warm-up."])
    (directory / "evaluation.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
