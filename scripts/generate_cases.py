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

# (substance, brand, dose range mg, route). Real drugs with plausible dose
# ranges and correct administration routes, so a reviewer who knows the domain
# does not find an inhaled statin or a 5000 mg warfarin dose. Substance names,
# not salt forms, to match the ontology's drug_name pattern.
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
    ("Simvastatin", "Zocor", (10.0, 40.0), "oral"),
    ("Rosuvastatin", "Crestor", (5.0, 40.0), "oral"),
    ("Amlodipine", "Norvasc", (2.5, 10.0), "oral"),
    ("Losartan", "Cozaar", (25.0, 100.0), "oral"),
    ("Metoprolol", "Lopressor", (25.0, 200.0), "oral"),
    ("Furosemide", "Lasix", (20.0, 80.0), "oral"),
    ("Hydrochlorothiazide", "Microzide", (12.5, 50.0), "oral"),
    ("Omeprazole", "Prilosec", (10.0, 40.0), "oral"),
    ("Levothyroxine", "Synthroid", (25.0, 200.0), "oral"),
    ("Sertraline", "Zoloft", (25.0, 200.0), "oral"),
    ("Escitalopram", "Lexapro", (5.0, 20.0), "oral"),
    ("Gabapentin", "Neurontin", (100.0, 900.0), "oral"),
    ("Tramadol", "Ultram", (50.0, 100.0), "oral"),
    ("Ciprofloxacin", "Cipro", (250.0, 750.0), "oral"),
    ("Azithromycin", "Zithromax", (250.0, 500.0), "oral"),
    ("Ceftriaxone", "Rocephin", (500.0, 2000.0), "intravenous"),
    ("Insulin glargine", "Lantus", (10.0, 60.0), "subcutaneous"),
    ("Empagliflozin", "Jardiance", (10.0, 25.0), "oral"),
    ("Sitagliptin", "Januvia", (25.0, 100.0), "oral"),
    ("Apixaban", "Eliquis", (2.5, 10.0), "oral"),
    ("Rivaroxaban", "Xarelto", (10.0, 20.0), "oral"),
    ("Clopidogrel", "Plavix", (75.0, 300.0), "oral"),
    ("Pregabalin", "Lyrica", (75.0, 300.0), "oral"),
    ("Duloxetine", "Cymbalta", (30.0, 120.0), "oral"),
    ("Montelukast", "Singulair", (4.0, 10.0), "oral"),
    ("Fluticasone", "Flovent", (50.0, 500.0), "inhalation"),
    ("Adalimumab", "Humira", (40.0, 80.0), "subcutaneous"),
    ("Allopurinol", "Zyloprim", (100.0, 300.0), "oral"),
    ("Spironolactone", "Aldactone", (25.0, 100.0), "oral"),
    ("Ondansetron", "Zofran", (4.0, 8.0), "intravenous"),
]

# (term, severity, outcome). Verbatim-style event terms with a clinically
# coherent severity and outcome so the SPARQL cross-field rules pass on the
# ground truth. Severity/outcome pairs deliberately span the whole vocabulary,
# including one fatal pair, so the corpus exercises every enum value.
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
    ("Headache", "mild", "recovered"),
    ("Diarrhoea", "mild", "recovered"),
    ("Vomiting", "moderate", "recovered"),
    ("Fatigue", "mild", "recovering"),
    ("Myalgia", "moderate", "recovering"),
    ("Rhabdomyolysis", "severe", "not_recovered"),
    ("Stevens-Johnson syndrome", "life_threatening", "not_recovered"),
    ("Toxic epidermal necrolysis", "fatal", "fatal"),
    ("Thrombocytopenia", "moderate", "recovering"),
    ("Agranulocytosis", "severe", "not_recovered"),
    ("QT prolongation", "severe", "recovered"),
    ("Tachycardia", "moderate", "recovered"),
    ("Hypotension", "moderate", "recovering"),
    ("Hyperkalaemia", "severe", "recovered"),
    ("Hypoglycaemia", "moderate", "recovered"),
    ("Pancreatitis", "severe", "recovering"),
    ("Hepatic failure", "fatal", "fatal"),
    ("Interstitial nephritis", "severe", "not_recovered"),
    ("Pruritus", "mild", "recovered"),
    ("Urticaria", "moderate", "recovered"),
    ("Peripheral oedema", "mild", "recovering"),
    ("Confusional state", "moderate", "recovering"),
    ("Seizure", "severe", "recovered"),
    ("Syncope", "moderate", "recovered"),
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
    parser.add_argument("-n", "--count", type=int, default=200)
    parser.add_argument("--seed", type=int, default=20260720)
    parser.add_argument("--out", type=Path, default=Path("data/cases"))
    args = parser.parse_args()

    rng = random.Random(args.seed)
    args.out.mkdir(parents=True, exist_ok=True)

    # Clear cases from a previous, possibly larger, run. Without this a run of
    # -n 200 after -n 500 leaves 300 stale files behind, and the next validation
    # or benchmark silently operates on a corpus of the wrong size.
    for stale in args.out.glob("CASE-*.json"):
        stale.unlink()

    for index in range(1, args.count + 1):
        truth = build_case(rng, index)
        narrative = _narrative(rng, truth)
        brand = truth.pop("_brand")
        record = {"case_id": truth["id"], "brand": brand, "narrative": narrative, "truth": truth}
        (args.out / f"{truth['id']}.json").write_text(json.dumps(record, indent=2) + "\n")

    print(f"wrote {args.count} cases to {args.out} (seed {args.seed})")


if __name__ == "__main__":
    main()
