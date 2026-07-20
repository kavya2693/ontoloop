"""Verifier tests.

These are the tests that matter most. If the verifier is wrong, the loop's stop
condition is wrong, and every number the project reports is meaningless.
"""

from __future__ import annotations

import pytest

from ontoloop.graph import case_to_graph
from ontoloop.models import Case
from ontoloop.verify import validate_graph, violations_by_constraint


def check(payload: dict) -> tuple[bool, list]:
    return validate_graph(case_to_graph(Case(**payload)))


def test_valid_case_conforms(valid_case: dict) -> None:
    conforms, violations = check(valid_case)
    assert conforms, [v.message for v in violations]
    assert violations == []


def test_validation_is_deterministic(valid_case: dict) -> None:
    """The stop condition is only trustworthy if repeated runs agree."""
    valid_case["events"][0]["severity"] = "not a severity"
    results = [check(valid_case) for _ in range(5)]
    assert len({(conforms, len(v)) for conforms, v in results}) == 1
    messages = {tuple(v.message for v in violations) for _, violations in results}
    assert len(messages) == 1


@pytest.mark.parametrize(
    ("mutation", "expected_constraint"),
    [
        (lambda c: c["events"][0].update(severity="very bad"), "InConstraintComponent"),
        (lambda c: c["events"][0].update(outcome="cured"), "InConstraintComponent"),
        (lambda c: c["patient"].update(sex="M"), "InConstraintComponent"),
        (
            lambda c: c["events"][0]["suspect_drug"].update(route="by mouth"),
            "InConstraintComponent",
        ),
        (lambda c: c["patient"].update(age=250), "MaxInclusiveConstraintComponent"),
        (lambda c: c["patient"].update(age=-3), "MinInclusiveConstraintComponent"),
        (
            lambda c: c["events"][0]["suspect_drug"].update(dose_mg=0.0),
            "MinInclusiveConstraintComponent",
        ),
        (lambda c: c["events"][0].update(id="event-1"), "PatternConstraintComponent"),
        (lambda c: c["events"][0].update(suspect_drug=None), "MinCountConstraintComponent"),
        (lambda c: c.update(events=[]), "MinCountConstraintComponent"),
        (
            lambda c: c["events"][0]["suspect_drug"].update(start_date="March 1 2026"),
            "DatatypeConstraintComponent",
        ),
    ],
)
def test_broken_records_are_rejected(valid_case: dict, mutation, expected_constraint: str) -> None:
    mutation(valid_case)
    conforms, violations = check(valid_case)
    assert not conforms
    assert expected_constraint in violations_by_constraint(violations)


def test_onset_before_drug_start_is_rejected(valid_case: dict) -> None:
    """A drug cannot cause an event that started before the first dose."""
    valid_case["events"][0]["onset_date"] = "2026-02-20"
    conforms, violations = check(valid_case)
    assert not conforms
    assert "SPARQLConstraintComponent" in violations_by_constraint(violations)
    assert "precedes suspect drug start" in violations[0].message


def test_onset_after_report_date_is_rejected(valid_case: dict) -> None:
    valid_case["events"][0]["onset_date"] = "2026-09-01"
    conforms, violations = check(valid_case)
    assert not conforms
    assert any("later than the case report date" in v.message for v in violations)


@pytest.mark.parametrize(
    ("outcome", "severity"),
    [("fatal", "mild"), ("fatal", "moderate"), ("recovered", "fatal")],
)
def test_severity_and_outcome_must_agree(valid_case: dict, outcome: str, severity: str) -> None:
    """Each of these is individually legal and jointly incoherent."""
    valid_case["events"][0]["outcome"] = outcome
    valid_case["events"][0]["severity"] = severity
    conforms, _ = check(valid_case)
    assert not conforms


@pytest.mark.parametrize(
    ("outcome", "severity"),
    [("fatal", "fatal"), ("recovered", "mild"), ("not_recovered", "severe")],
)
def test_coherent_severity_outcome_pairs_pass(
    valid_case: dict, outcome: str, severity: str
) -> None:
    valid_case["events"][0]["outcome"] = outcome
    valid_case["events"][0]["severity"] = severity
    conforms, violations = check(valid_case)
    assert conforms, [v.message for v in violations]


def test_hallucinated_property_is_rejected(valid_case: dict) -> None:
    """A property the ontology does not define must not slip through."""
    valid_case["events"][0]["causality_score"] = 0.87
    conforms, violations = check(valid_case)
    assert not conforms
    assert "ClosedConstraintComponent" in violations_by_constraint(violations)


def test_violation_renders_an_actionable_instruction(valid_case: dict) -> None:
    valid_case["events"][0]["severity"] = "very bad"
    _, violations = check(valid_case)
    instruction = violations[0].as_instruction()
    assert instruction.startswith("- AE-000001.severity:")
    assert "very bad" in instruction
