"""Generate synthetic case narratives.

Every narrative is written from a known ground-truth record, so we can score
extraction against the truth instead of against a model's opinion. The prose is
deliberately awkward in the ways real safety narratives are awkward: dates
written five different ways, severity implied rather than stated, the drug named
by brand in one sentence and by substance in another, and irrelevant history
mixed in to give the extractor something to trip over.

Seeded, so the corpus is byte-identical on every machine.
"""

from __future__ import annotations

import argparse
import json
import random
from datetime import date, timedelta
from pathlib import Path

DRUGS = [
    ("Metformin", "Glucophage", (500.0, 1000.0), "oral"),
    ("Atorvastatin", "Lipitor", (10.0, 80.0), "oral"),
    ("Lisinopril", "Zestril", (5.0, 40.0), "oral"),
    ("Amoxicillin", "Amoxil", (250.0, 875.0), "oral"),
    ("Warfarin", "Coumadin", (2.0, 10.0), "oral"),
    ("Methotrexate", "Trexall", (7.5, 25.0), "oral"),
    ("Enoxaparin", "Lovenox", (40.0, 100.0), "subcutaneous"),
    ("Vancomycin", "Vancocin", (500.0, 1500.0), "intravenous"),
    ("Prednisone", "Deltasone", (5.0, 60.0), "oral"),
    ("Salbutamol", "Ventolin", (100.0, 400.0), "inhalation"),
]

EVENTS = [
    ("Nausea", "mild", "recovered"),
    ("Severe rash", "severe", "recovering"),
    ("Acute kidney injury", "severe", "not_recovered"),
    ("Anaphylaxis", "life_threatening", "recovered"),
    ("Gastrointestinal haemorrhage", "severe", "recovering"),
    ("Hepatotoxicity", "moderate", "recovering"),
    ("Dizziness", "mild", "recovered"),
    ("Neutropenia", "moderate", "not_recovered"),
    ("Angioedema", "life_threatening", "recovered"),
    ("Bradycardia", "moderate", "recovered"),
]

SEVERITY_PHRASE = {
    "mild": ["mild", "slight", "described as not troubling"],
    "moderate": ["moderate", "of moderate intensity", "enough to interrupt daily activity"],
    "severe": ["severe", "marked", "requiring hospital admission"],
    "life_threatening": ["life-threatening", "requiring intensive care", "with airway compromise"],
    "fatal": ["fatal", "resulting in death"],
}

OUTCOME_PHRASE = {
    "recovered": ["has since fully recovered", "resolved without sequelae"],
    "recovering": ["is improving at the time of reporting", "remains under observation, improving"],
    "not_recovered": ["has not recovered", "remains symptomatic"],
    "fatal": ["died", "the patient did not survive"],
    "unknown": ["outcome could not be established", "was lost to follow-up"],
}

HISTORY = [
    "The patient has a ten year history of type 2 diabetes.",
    "Past medical history includes hypertension and hyperlipidaemia.",
    "No known drug allergies were documented at intake.",
    "The patient is a lifelong non-smoker.",
    "Family history is notable for early cardiac disease.",
    "The patient reported occasional alcohol use.",
]

DATE_STYLES = [
    lambda d: d.isoformat(),
    lambda d: d.strftime("%d %B %Y"),
    lambda d: d.strftime("%B %d, %Y"),
    lambda d: d.strftime("%d/%m/%Y"),
]


def _narrative(rng: random.Random, truth: dict) -> str:
    patient = truth["patient"]
    event = truth["events"][0]
    drug = event["suspect_drug"]
    brand = truth["_brand"]

    start = date.fromisoformat(drug["start_date"])
    onset = date.fromisoformat(event["onset_date"])
    reported = date.fromisoformat(truth["report_date"])
    day_gap = (onset - start).days

    sex_word = {"male": "man", "female": "woman"}.get(patient["sex"], "patient")
    dose = drug["dose_mg"]
    dose_text = f"{dose:g} mg"

    style = rng.choice(DATE_STYLES)
    severity_text = rng.choice(SEVERITY_PHRASE[event["severity"]])
    outcome_text = rng.choice(OUTCOME_PHRASE[event["outcome"]])

    opening = rng.choice(
        [
            f"A {patient['age']}-year-old {sex_word} was started on {brand} "
            f"({drug['drug_name']}) {dose_text} {drug['route']} on {style(start)}.",
            f"{brand} {dose_text} was prescribed {drug['route']} to a {patient['age']} year old "
            f"{sex_word}, first dose {style(start)}.",
            f"The reporter describes a {patient['age']}-year-old {sex_word} taking "
            f"{drug['drug_name']} (marketed as {brand}) at {dose_text}, commenced {style(start)}.",
        ]
    )

    middle = rng.choice(
        [
            f"On day {day_gap} of therapy the patient developed {event['term'].lower()}, "
            f"{severity_text}.",
            f"Approximately {day_gap} days later {event['term'].lower()} was noted, "
            f"{severity_text}.",
            f"{event['term']} appeared {day_gap} days after the first dose and was "
            f"{severity_text}.",
        ]
    )

    closing = f"The patient {outcome_text}. The case was reported on {style(reported)}."
    history = rng.sample(HISTORY, 2 if rng.random() < 0.35 else 1)

    return " ".join([opening, *history, middle, closing])


def build_case(rng: random.Random, index: int) -> dict:
    substance, brand, dose_range, route = rng.choice(DRUGS)
    term, severity, outcome = rng.choice(EVENTS)

    start = date(2026, 1, 1) + timedelta(days=rng.randint(0, 200))
    onset = start + timedelta(days=rng.randint(1, 21))
    reported = onset + timedelta(days=rng.randint(1, 30))

    dose = round(rng.uniform(*dose_range), 1)

    truth = {
        "id": f"CASE-{index:06d}",
        "report_date": reported.isoformat(),
        "patient": {
            "id": f"PT-{index:06d}",
            "age": rng.randint(18, 89),
            "sex": rng.choice(["male", "female"]),
        },
        "events": [
            {
                "id": f"AE-{index:06d}",
                "term": term,
                "severity": severity,
                "outcome": outcome,
                "onset_date": onset.isoformat(),
                "suspect_drug": {
                    "id": f"DRUG-{index:06d}",
                    "drug_name": substance,
                    "dose_mg": dose,
                    "route": route,
                    "start_date": start.isoformat(),
                },
            }
        ],
        "_brand": brand,
    }
    return truth


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-n", "--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20260720)
    parser.add_argument("--out", type=Path, default=Path("data/cases"))
    args = parser.parse_args()

    rng = random.Random(args.seed)
    args.out.mkdir(parents=True, exist_ok=True)

    for index in range(1, args.count + 1):
        truth = build_case(rng, index)
        narrative = _narrative(rng, truth)
        brand = truth.pop("_brand")
        record = {"case_id": truth["id"], "brand": brand, "narrative": narrative, "truth": truth}
        (args.out / f"{truth['id']}.json").write_text(json.dumps(record, indent=2) + "\n")

    print(f"wrote {args.count} cases to {args.out} (seed {args.seed})")


if __name__ == "__main__":
    main()
