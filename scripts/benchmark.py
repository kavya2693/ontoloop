"""Run the three arms of the comparison and write the results table.

The question the benchmark exists to answer: does a small model wrapped in a
verifier loop get you what a large model gets you in one pass, and at what cost?
Arms:
  small      llama3.2:3b, single extraction, no repair
  large      phi4:14b, single extraction, no repair
  small+loop llama3.2:3b extraction, repaired against SHACL until it conforms
  large+loop phi4:14b extraction, repaired by llama3.2:3b against SHACL

Everything runs locally on CPU, so wall-clock is the cost axis rather than
dollars. Token counts are reported too, since that is what would translate to a
bill on hosted inference.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

from ontoloop.config import settings
from ontoloop.graph import case_to_graph
from ontoloop.loop import run_case
from ontoloop.score import score_case
from ontoloop.verify import validate_graph
from ontoloop.workers import extract

ARMS = ("small", "large", "small+loop", "large+loop")


def _single_pass(narrative: str, number: int, model: str) -> dict:
    started = time.perf_counter()
    try:
        case, completion = extract(narrative, number, model=model)
    except Exception as exc:
        return {
            "case": None,
            "conforms": False,
            "violations": -1,
            "seconds": time.perf_counter() - started,
            "output_tokens": 0,
            "calls": 1,
            "error": f"{type(exc).__name__}: {exc}",
        }
    conforms, violations = validate_graph(case_to_graph(case))
    return {
        "case": case,
        "conforms": conforms,
        "violations": len(violations),
        "seconds": completion.seconds,
        "output_tokens": completion.output_tokens,
        "calls": 1,
        "error": None,
    }


def _looped(narrative: str, number: int, model: str, repair: str | None = None) -> dict:
    # Both the extraction and the repair run on the small model. The point of
    # the arm is to see how far a 3B model gets when a verifier keeps it honest,
    # so letting the large model do the extraction here would prove nothing.
    result = run_case(narrative, number, extract_model=model, repair_model=repair or model)
    return {
        "case": result.best_case,
        "conforms": result.conforms,
        "violations": len(result.best_violations),
        "seconds": result.total_seconds,
        "output_tokens": result.total_output_tokens,
        "calls": result.llm_calls,
        "error": result.error,
        "stop_reason": result.stop_reason,
        "first_pass_violations": result.first_pass_violations,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-n", "--count", type=int, default=20)
    parser.add_argument("--cases", type=Path, default=Path("data/cases"))
    parser.add_argument("--out", type=Path, default=Path("benchmarks/raw_results.json"))
    parser.add_argument("--arms", nargs="+", default=list(ARMS), choices=ARMS)
    args = parser.parse_args()

    files = sorted(args.cases.glob("CASE-*.json"))[: args.count]
    if not files:
        raise SystemExit(f"no cases in {args.cases}; run scripts/generate_cases.py first")

    small, large = settings.repair_model, settings.extract_model
    records = []

    for position, path in enumerate(files, start=1):
        payload = json.loads(path.read_text())
        number = int(payload["case_id"].split("-")[1])
        row: dict[str, object] = {"case_id": payload["case_id"]}

        for arm in args.arms:
            if arm == "small":
                outcome = _single_pass(payload["narrative"], number, small)
            elif arm == "large":
                outcome = _single_pass(payload["narrative"], number, large)
            elif arm == "small+loop":
                outcome = _looped(payload["narrative"], number, small)
            else:
                # The combination the three-arm result points at: pay for the
                # large model once on the hard step, repair on the cheap one.
                outcome = _looped(payload["narrative"], number, large, repair=small)

            score = score_case(outcome["case"], payload["truth"])
            row[arm] = {key: value for key, value in outcome.items() if key != "case"} | {
                "accuracy": score.accuracy,
                "wrong_fields": score.wrong_fields,
            }

            print(
                f"[{position}/{len(files)}] {payload['case_id']} {arm:11s} "
                f"conforms={outcome['conforms']!s:5s} viol={outcome['violations']:2d} "
                f"acc={score.accuracy:.0%} {outcome['seconds']:6.1f}s calls={outcome['calls']}",
                flush=True,
            )

        records.append(row)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(records, indent=2) + "\n")

    print("\n" + "=" * 78)
    header = (
        f"{'arm':12s} {'conform':>8s} {'accuracy':>9s} "
        f"{'p50 s':>7s} {'total s':>9s} {'out tok':>9s} {'calls':>6s}"
    )
    print(header)
    print("-" * 78)
    for arm in args.arms:
        rows = [r[arm] for r in records]
        conform_rate = sum(1 for r in rows if r["conforms"]) / len(rows)
        accuracy = statistics.mean(r["accuracy"] for r in rows)
        seconds = [r["seconds"] for r in rows]
        print(
            f"{arm:12s} {conform_rate:7.0%} {accuracy:8.1%} {statistics.median(seconds):7.1f} "
            f"{sum(seconds):9.1f} {sum(r['output_tokens'] for r in rows):9d} "
            f"{sum(r['calls'] for r in rows):6d}"
        )
    print("=" * 78)
    print(f"raw results: {args.out}")


if __name__ == "__main__":
    main()
