"""The two worker steps: first extraction, then constraint-guided repair.

The repair prompt is the interesting one. It never says "fix this" in the
abstract. It hands the model the exact SHACL messages, which name the node, the
property and the legal values, so the model is doing a bounded edit rather than
a second guess at the whole document. That is why a 3B model is enough for it.
"""

from __future__ import annotations

import json

from ontoloop.config import settings
from ontoloop.llm import Completion, complete, parse_json
from ontoloop.models import Case, Violation

SCHEMA_HINT = """Return a single JSON object with exactly this shape:

{
  "id": "CASE-000123",
  "report_date": "YYYY-MM-DD",
  "patient": {"id": "PT-000123", "age": 0, "sex": "male|female|other|unknown"},
  "events": [
    {
      "id": "AE-000123",
      "term": "verbatim event term",
      "severity": "mild|moderate|severe|life_threatening|fatal",
      "outcome": "recovered|recovering|not_recovered|fatal|unknown",
      "onset_date": "YYYY-MM-DD",
      "suspect_drug": {
        "id": "DRUG-000123",
        "drug_name": "SubstanceName",
        "dose_mg": 0.0,
        "route": "oral|intravenous|subcutaneous|intramuscular|topical|inhalation",
        "start_date": "YYYY-MM-DD"
      }
    }
  ]
}

Rules:
- All four ids use the case number given to you, zero padded to six digits.
- Every date is ISO 8601. Convert any other format you find in the text.
- drug_name is the substance, never the brand name.
- dose_mg is a number in milligrams, no units in the string.
- Add no properties beyond those listed above.
- Output JSON only, no commentary."""


def extract(narrative: str, case_number: int, model: str | None = None) -> tuple[Case, Completion]:
    prompt = f"""You are reading an adverse drug event report and turning it into structured data.

Case number: {case_number:06d}

Narrative:
{narrative}

{SCHEMA_HINT}"""

    completion = complete(prompt, model or settings.extract_model)
    return Case(**parse_json(completion.text)), completion


def repair(
    case: Case,
    violations: list[Violation],
    narrative: str,
    model: str | None = None,
) -> tuple[Case, Completion]:
    problems = "\n".join(violation.as_instruction() for violation in violations)
    # Nulls are kept in deliberately. A missing field is the single most common
    # failure of the small extractor, and dropping nulls here would hand the
    # repair step a record with no visible hole to fill.
    current = json.dumps(case.model_dump(exclude_none=False), indent=2)

    prompt = f"""A structured adverse event record failed validation against its schema.
Fix only the fields named below. Leave everything else exactly as it is.

Validation failures:
{problems}

Current record:
{current}

Source narrative, for checking facts:
{narrative}

{SCHEMA_HINT}"""

    completion = complete(prompt, model or settings.repair_model)
    return Case(**parse_json(completion.text)), completion
