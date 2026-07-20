"""Scoring tests.

Scoring is what separates "the record is well formed" from "the record is
right", so it needs to be strict in the places that matter and forgiving only
where the source text is genuinely ambiguous.
"""

from __future__ import annotations

import copy

from ontoloop.models import Case
from ontoloop.score import FIELDS, score_case


def test_exact_match_scores_full(valid_case: dict) -> None:
    score = score_case(Case(**valid_case), valid_case)
    assert score.accuracy == 1.0
    assert score.wrong_fields == []


def test_missing_prediction_scores_zero(valid_case: dict) -> None:
    score = score_case(None, valid_case)
    assert score.accuracy == 0.0
    assert len(score.wrong_fields) == len(FIELDS)


def test_wrong_drug_is_counted_even_though_it_conforms(valid_case: dict) -> None:
    """The gap the conformance number hides: a valid record naming the wrong drug."""
    predicted = copy.deepcopy(valid_case)
    predicted["events"][0]["suspect_drug"]["drug_name"] = "Atorvastatin"

    score = score_case(Case(**predicted), valid_case)

    assert "drug.drug_name" in score.wrong_fields
    assert score.accuracy == 0.9


def test_event_term_casing_is_forgiven(valid_case: dict) -> None:
    predicted = copy.deepcopy(valid_case)
    predicted["events"][0]["term"] = "  nausea  "
    assert score_case(Case(**predicted), valid_case).accuracy == 1.0


def test_dose_tolerance_accepts_rounding_but_not_a_different_dose(valid_case: dict) -> None:
    close = copy.deepcopy(valid_case)
    close["events"][0]["suspect_drug"]["dose_mg"] = 500.02
    assert score_case(Case(**close), valid_case).accuracy == 1.0

    wrong = copy.deepcopy(valid_case)
    wrong["events"][0]["suspect_drug"]["dose_mg"] = 250.0
    assert "drug.dose_mg" in score_case(Case(**wrong), valid_case).wrong_fields


def test_null_field_counts_as_wrong(valid_case: dict) -> None:
    predicted = copy.deepcopy(valid_case)
    predicted["events"][0]["suspect_drug"]["start_date"] = None
    assert "drug.start_date" in score_case(Case(**predicted), valid_case).wrong_fields


def test_dates_must_match_exactly(valid_case: dict) -> None:
    predicted = copy.deepcopy(valid_case)
    predicted["events"][0]["onset_date"] = "2026-03-05"
    assert "event.onset_date" in score_case(Case(**predicted), valid_case).wrong_fields
