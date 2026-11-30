"""Run the starter fee-table demo against the fictional catalog."""
import argparse
import json
from pathlib import Path

from .answer import answer
from .ingest import DATA, load_passages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keyword-only", action="store_true", help="Use the keyword baseline.")
    parser.add_argument("--archive", action="store_true")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--ask")
    group.add_argument("--inspect", action="store_true")
    group.add_argument("--evaluate", type=Path)
    args = parser.parse_args()
    passages = list(load_passages(DATA / "catalog.json"))
    if args.inspect:
        output = {"documents": len({p.document for p in passages}), "passages": len(passages)}
    elif args.evaluate:
        cases = json.loads(args.evaluate.read_text(encoding="utf-8"))
        results = []
        for case in cases:
            response = answer(case["question"], passages, archive=case.get("archive", False))
            expected_location = (case.get("source"), case.get("page"), case.get("section"))
            locations = {(c["document"], c["page"], c["section"]) for c in response["citations"]}
            matched = locations == ({expected_location} if case.get("source") else set())
            results.append({"question": case["question"], "answer": response["answer"],
                            "passed": case["expected"].casefold() in response["answer"].casefold() and matched})
        output = {"failed": sum(not row["passed"] for row in results), "cases": results}
    else:
        output = answer(args.ask, passages, archive=args.archive)
    print(json.dumps(output, indent=2, ensure_ascii=True))
    return int(bool(output.get("failed")))


if __name__ == "__main__":
    raise SystemExit(main())
