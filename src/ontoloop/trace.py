"""Run persistence.

One JSONL line per case, appended as the run proceeds rather than written at the
end, so a run that dies halfway still leaves usable evidence behind. The trace
carries every round: which model, how many tokens, how long, and which
constraints were still failing at that point.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from ontoloop.config import settings
from ontoloop.loop import LoopResult


def run_directory(name: str | None = None) -> Path:
    stamp = name or datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = Path(settings.runs_dir) / stamp
    path.mkdir(parents=True, exist_ok=True)
    return path


def append(directory: Path, result: LoopResult) -> None:
    with (directory / "trace.jsonl").open("a") as handle:
        handle.write(json.dumps(result.summary()) + "\n")


def write_graph(directory: Path, result: LoopResult) -> Path | None:
    """Persist the accepted graph as Turtle. Only conformant graphs are written."""
    if not result.conforms or result.best_case is None:
        return None
    from ontoloop.graph import case_to_graph

    path = directory / "graphs" / f"{result.case_id}.ttl"
    path.parent.mkdir(parents=True, exist_ok=True)
    case_to_graph(result.best_case).serialize(destination=path, format="turtle")
    return path


def summarise(results: list[LoopResult]) -> dict:
    if not results:
        return {}
    conformant = [r for r in results if r.conforms]
    first_pass_clean = [r for r in results if r.first_pass_violations == 0]
    reasons: dict[str, int] = {}
    for result in results:
        reasons[result.stop_reason] = reasons.get(result.stop_reason, 0) + 1

    return {
        "cases": len(results),
        "conformant": len(conformant),
        "conformance_rate": round(len(conformant) / len(results), 4),
        "clean_on_first_pass": len(first_pass_clean),
        "rescued_by_repair": len(conformant) - len(first_pass_clean),
        "stop_reasons": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
        "llm_calls": sum(r.llm_calls for r in results),
        "total_seconds": round(sum(r.total_seconds for r in results), 1),
        "total_output_tokens": sum(r.total_output_tokens for r in results),
    }
