"""Loop control-flow tests.

No model is called here. The extract and repair steps are replaced with scripted
responses so the stop conditions can be tested exactly, which also means CI does
not need a GPU, an API key, or a running Ollama.
"""

from __future__ import annotations

import copy

import pytest

from ontoloop import loop as loop_module
from ontoloop.llm import Completion
from ontoloop.models import Case

COMPLETION = Completion(text="", model="stub", prompt_tokens=100, output_tokens=50, seconds=1.0)


def scripted(payloads: list[dict]):
    """Return a fake worker that yields each payload in turn."""
    remaining = list(payloads)

    def worker(*args, **kwargs):
        payload = remaining.pop(0) if remaining else payloads[-1]
        return Case(**payload), COMPLETION

    return worker


@pytest.fixture
def broken(valid_case: dict) -> dict:
    case = copy.deepcopy(valid_case)
    case["events"][0]["severity"] = "very bad"
    return case


def test_clean_extraction_skips_repair(monkeypatch, valid_case: dict) -> None:
    monkeypatch.setattr(loop_module, "extract", scripted([valid_case]))
    monkeypatch.setattr(loop_module, "repair", scripted([valid_case]))

    result = loop_module.run_case("narrative", 1)

    assert result.conforms
    assert result.stop_reason == "conformant"
    assert result.llm_calls == 1, "a clean first pass must not pay for a repair"
    assert result.first_pass_violations == 0


def test_repair_rescues_a_broken_extraction(monkeypatch, valid_case: dict, broken: dict) -> None:
    monkeypatch.setattr(loop_module, "extract", scripted([broken]))
    monkeypatch.setattr(loop_module, "repair", scripted([valid_case]))

    result = loop_module.run_case("narrative", 1)

    assert result.conforms
    assert result.stop_reason == "conformant"
    assert result.first_pass_violations == 1
    assert result.llm_calls == 2


def test_loop_stops_when_repair_stops_helping(monkeypatch, broken: dict) -> None:
    """Two rounds with no reduction and the loop gives up rather than burning budget."""
    monkeypatch.setattr(loop_module, "extract", scripted([broken]))
    monkeypatch.setattr(loop_module, "repair", scripted([broken]))

    result = loop_module.run_case("narrative", 1, max_rounds=10, patience=2)

    assert not result.conforms
    assert result.stop_reason == "no_progress"
    assert result.llm_calls == 3, "one extraction plus exactly two failed repairs"


def test_loop_keeps_the_best_graph_not_the_last(monkeypatch, valid_case: dict) -> None:
    """A repair that makes things worse must be discarded."""
    two_bad = copy.deepcopy(valid_case)
    two_bad["events"][0]["severity"] = "very bad"
    two_bad["patient"]["age"] = 250

    one_bad = copy.deepcopy(valid_case)
    one_bad["events"][0]["severity"] = "very bad"

    much_worse = copy.deepcopy(valid_case)
    much_worse["events"][0]["severity"] = "very bad"
    much_worse["patient"]["age"] = 250
    much_worse["patient"]["sex"] = "M"
    much_worse["events"][0]["suspect_drug"]["route"] = "by mouth"

    monkeypatch.setattr(loop_module, "extract", scripted([two_bad]))
    monkeypatch.setattr(loop_module, "repair", scripted([one_bad, much_worse, much_worse]))

    result = loop_module.run_case("narrative", 1, max_rounds=6, patience=2)

    assert not result.conforms
    assert len(result.best_violations) == 1, "the regression must not be adopted"


def test_budget_is_respected(monkeypatch, valid_case: dict) -> None:
    """Steadily improving but never clean: stop at the round budget."""
    stages = []
    for extra in range(4, 0, -1):
        stage = copy.deepcopy(valid_case)
        stage["events"][0]["severity"] = "very bad"
        if extra >= 2:
            stage["patient"]["age"] = 250
        if extra >= 3:
            stage["patient"]["sex"] = "M"
        if extra >= 4:
            stage["events"][0]["suspect_drug"]["route"] = "by mouth"
        stages.append(stage)

    monkeypatch.setattr(loop_module, "extract", scripted([stages[0]]))
    monkeypatch.setattr(loop_module, "repair", scripted(stages[1:]))

    result = loop_module.run_case("narrative", 1, max_rounds=2, patience=5)

    assert result.stop_reason == "budget_exhausted"
    assert result.llm_calls == 3, "one extraction plus the two budgeted repairs"


def test_extraction_failure_is_reported_not_raised(monkeypatch) -> None:
    def explode(*args, **kwargs):
        raise ValueError("model returned prose instead of JSON")

    monkeypatch.setattr(loop_module, "extract", explode)

    result = loop_module.run_case("narrative", 1)

    assert not result.conforms
    assert result.stop_reason == "extract_failed"
    assert result.error is not None
    assert "prose instead of JSON" in result.error


def test_summary_is_serialisable(monkeypatch, valid_case: dict) -> None:
    import json

    monkeypatch.setattr(loop_module, "extract", scripted([valid_case]))
    result = loop_module.run_case("narrative", 1)

    assert json.loads(json.dumps(result.summary()))["conforms"] is True
