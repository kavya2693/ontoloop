"""Trace and summary tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ontoloop.graph import case_to_graph
from ontoloop.loop import LoopResult, Round
from ontoloop.models import Case
from ontoloop.trace import append, summarise, write_graph
from ontoloop.verify import validate_graph


def make_result(case: Case, conforms: bool, stop_reason: str, first_pass: int) -> LoopResult:
    conformant, violations = validate_graph(case_to_graph(case))
    return LoopResult(
        case_id=case.id,
        conforms=conforms,
        stop_reason=stop_reason,
        rounds=[
            Round(
                index=0,
                step="extract",
                model="stub",
                violations=first_pass,
                prompt_tokens=100,
                output_tokens=50,
                seconds=1.5,
            )
        ],
        best_case=case,
        best_violations=violations if not conformant else [],
        first_pass_violations=first_pass,
        started_at="2026-07-20T00:00:00+00:00",
    )


@pytest.fixture
def result(valid_case: dict) -> LoopResult:
    return make_result(Case(**valid_case), True, "conformant", 0)


def test_trace_is_one_json_object_per_line(tmp_path: Path, result: LoopResult) -> None:
    append(tmp_path, result)
    append(tmp_path, result)

    lines = (tmp_path / "trace.jsonl").read_text().strip().split("\n")
    assert len(lines) == 2
    assert json.loads(lines[0])["case_id"] == "CASE-000001"


def test_conformant_graph_is_written_as_turtle(tmp_path: Path, result: LoopResult) -> None:
    path = write_graph(tmp_path, result)
    assert path is not None and path.exists()
    assert "pv:CASE-000001" in path.read_text()


def test_non_conformant_graph_is_not_written(tmp_path: Path, valid_case: dict) -> None:
    """Only graphs that passed the verifier are persisted."""
    valid_case["events"][0]["severity"] = "very bad"
    failed = make_result(Case(**valid_case), False, "no_progress", 1)
    assert write_graph(tmp_path, failed) is None


def test_summary_separates_first_pass_from_rescued(valid_case: dict) -> None:
    clean = make_result(Case(**valid_case), True, "conformant", 0)
    rescued = make_result(Case(**valid_case), True, "conformant", 3)
    broken = valid_case | {}
    broken["events"][0]["severity"] = "very bad"
    failed = make_result(Case(**broken), False, "no_progress", 2)

    stats = summarise([clean, rescued, failed])

    assert stats["cases"] == 3
    assert stats["conformant"] == 2
    assert stats["clean_on_first_pass"] == 1
    assert stats["rescued_by_repair"] == 1, "the number the loop exists to move"
    assert stats["stop_reasons"] == {"conformant": 2, "no_progress": 1}


def test_summary_of_nothing_is_empty() -> None:
    assert summarise([]) == {}
