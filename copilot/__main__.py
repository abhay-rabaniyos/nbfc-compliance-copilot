"""Run the local demo, inspect retrieval, or evaluate the starter corpus."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from .answer import answer
from .encoder import Encoder
from .evaluation import evaluate, write_report
from .ingest import DATA, load_passages
from .local_model import LlamaCpp, Ollama
from .reranker import Reranker
from .retrieval import retrieve

STRATEGIES = ("keyword", "vector", "hybrid")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=DATA / "catalog.json")
    parser.add_argument("--document", action="append", metavar="ID",
                        help="Limit to the named document ID. Repeat to include more documents.")
    parser.add_argument("--keyword-only", action="store_true", help="Run without loading Ollama.")
    parser.add_argument("--no-llm", action="store_true", help="Skip generative answers.")
    parser.add_argument("--embedding", choices=("ollama", "onnx"), default="ollama")
    parser.add_argument("--model", help="Model name or alias served by the selected runtime.")
    parser.add_argument("--runtime", choices=("ollama", "llama-cpp"), default="ollama")
    parser.add_argument("--archive", action="store_true", help="Search superseded documents.")
    parser.add_argument("--strategy", choices=STRATEGIES)
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument("--retrieval-only", action="store_true",
                        help="Evaluate evidence ranking without generating answers.")
    parser.add_argument("--compare", choices=(*STRATEGIES, "without-reranking"))
    parser.add_argument("--report-dir", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ask")
    group.add_argument("--search", help="Show ranked source passages without generating an answer.")
    group.add_argument("--inspect", action="store_true")
    group.add_argument("--evaluate", type=Path)
    args = parser.parse_args()
    if not args.evaluate and (args.retrieval_only or args.compare or args.report_dir):
        parser.error("--retrieval-only, --compare, and --report-dir require --evaluate.")
    if args.compare == "without-reranking" and not args.rerank:
        parser.error("--compare without-reranking requires --rerank.")
    if args.keyword_only and args.embedding != "ollama":
        parser.error("Use --no-llm --embedding onnx to run local vector search without Ollama.")
    try:
        passages = list(load_passages(args.catalog, args.document))
        if args.inspect:
            result = {"documents": len({p.document for p in passages}), "passages": len(passages)}
            print(json.dumps(result, indent=2))
            return 0
        ollama = Ollama(chat=args.model if args.runtime == "ollama" and args.model
                        else "granite3.3:2b")
        model = None
        if not (args.keyword_only or args.no_llm or args.retrieval_only):
            model = LlamaCpp(args.model or "granite-3.3-2b") if args.runtime == "llama-cpp" else ollama
        encoder = Encoder() if args.embedding == "onnx" else None
        if not args.keyword_only and encoder is None:
            encoder = ollama
        reranker = Reranker() if args.rerank else None
        if args.search:
            hits = retrieve(args.search, passages, encoder, args.archive,
                            strategy=args.strategy, reranker=reranker)
            result = [{"rank": index, "score": round(score, 6), **asdict(passage)}
                      for index, (passage, score) in enumerate(hits, 1)]
        elif args.evaluate:
            evaluation = {"retrieval_only": args.retrieval_only, "encoder": encoder}
            report = evaluate(args.evaluate, passages, model, strategy=args.strategy,
                              reranker=reranker, **evaluation)
            reports = [report]
            if args.compare:
                without_reranker = args.compare == "without-reranking"
                reports.append(evaluate(
                    args.evaluate, passages, model,
                    strategy=args.strategy if without_reranker else args.compare,
                    reranker=None if without_reranker else reranker, **evaluation,
                ))
            if args.report_dir:
                write_report(args.report_dir, reports)
            result = report if not args.compare else {
                "comparisons": reports, "failed": sum(entry["failed"] or 0 for entry in reports)
            }
        else:
            result = answer(args.ask, passages, model, args.archive,
                            strategy=args.strategy, reranker=reranker, encoder=encoder)
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return int(isinstance(result, dict) and bool(result.get("failed")))


if __name__ == "__main__":
    raise SystemExit(main())
