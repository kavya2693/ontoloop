from __future__ import annotations

import copy

import pytest

VALID_CASE = {
    "id": "CASE-000001",
    "report_date": "2026-03-10",
    "patient": {"id": "PT-000001", "age": 62, "sex": "male"},
    "events": [
        {
            "id": "AE-000001",
            "term": "Nausea",
            "severity": "severe",
            "outcome": "recovered",
            "onset_date": "2026-03-04",
            "suspect_drug": {
                "id": "DRUG-000001",
                "drug_name": "Metformin",
                "dose_mg": 500.0,
                "route": "oral",
                "start_date": "2026-03-01",
            },
        }
    ],
}


@pytest.fixture
def valid_case() -> dict:
    return copy.deepcopy(VALID_CASE)
