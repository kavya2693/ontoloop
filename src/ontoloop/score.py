"""Field-level accuracy against ground truth.

Conformance and correctness are different questions and the distinction is the
whole reason this file exists. A record can satisfy every SHACL shape and still
name the wrong drug. SHACL proves the record is well formed; only ground truth
proves it is right. Reporting one without the other would overstate what the
loop does.
"""

from __future__ import annotations

from dataclasses import dataclass

from ontoloop.models import Case

FIELDS = (
    "patient.age",
    "patient.sex",
    "event.term",
    "event.severity",
    "event.outcome",
    "event.onset_date",
    "drug.drug_name",
    "drug.dose_mg",
    "drug.route",
    "drug.start_date",
)


@dataclass
class Score:
    correct: int
    total: int
    wrong_fields: list[str]

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0


def _flatten(payload: dict) -> dict[str, object]:
    event = (payload.get("events") or [{}])[0]
    drug = event.get("suspect_drug") or {}
    patient = payload.get("patient") or {}
    return {
        "patient.age": patient.get("age"),
        "patient.sex": patient.get("sex"),
        "event.term": event.get("term"),
        "event.severity": event.get("severity"),
        "event.outcome": event.get("outcome"),
        "event.onset_date": event.get("onset_date"),
        "drug.drug_name": drug.get("drug_name"),
        "drug.dose_mg": drug.get("dose_mg"),
        "drug.route": drug.get("route"),
        "drug.start_date": drug.get("start_date"),
    }


def _equal(field: str, predicted: object, actual: object) -> bool:
    if predicted is None or actual is None:
        return predicted == actual
    if field == "drug.dose_mg":
        try:
            return abs(float(str(predicted)) - float(str(actual))) < 0.05
        except (TypeError, ValueError):
            return False
    if field == "patient.age":
        try:
            return int(str(predicted)) == int(str(actual))
        except (TypeError, ValueError):
            return False
    # Event terms are free text in the source, so casing and surrounding
    # whitespace are not treated as errors. Everything else is exact.
    return str(predicted).strip().casefold() == str(actual).strip().casefold()


def score_case(predicted: Case | None, truth: dict) -> Score:
    if predicted is None:
        return Score(correct=0, total=len(FIELDS), wrong_fields=list(FIELDS))

    got = _flatten(predicted.model_dump(exclude_none=False))
    want = _flatten(truth)

    wrong = [field for field in FIELDS if not _equal(field, got[field], want[field])]
    return Score(correct=len(FIELDS) - len(wrong), total=len(FIELDS), wrong_fields=wrong)
