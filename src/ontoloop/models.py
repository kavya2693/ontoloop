"""Typed record shapes the extractor is asked to produce.

These mirror ontology/pharmacovigilance.yaml but deliberately stay permissive:
pydantic here only guarantees the payload is structurally parseable. Semantic
correctness is SHACL's job, not pydantic's. If we validated hard here we would
throw away the violations the repair loop needs to see.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Patient(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = ""
    age: int | None = None
    sex: str | None = None


class DrugAdministration(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = ""
    drug_name: str | None = None
    dose_mg: float | None = None
    route: str | None = None
    start_date: str | None = None


class AdverseEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = ""
    term: str | None = None
    severity: str | None = None
    outcome: str | None = None
    onset_date: str | None = None
    suspect_drug: DrugAdministration | None = None


class Case(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str = ""
    report_date: str | None = None
    patient: Patient | None = None
    events: list[AdverseEvent] = Field(default_factory=list)


class Violation(BaseModel):
    """One SHACL constraint failure, flattened into something an LLM can act on."""

    focus_node: str
    path: str | None
    message: str
    constraint: str
    value: str | None = None

    def as_instruction(self) -> str:
        """Render the violation as something a small model can act on.

        SHACL's default messages are written for a validation report, not for a
        model being asked to make an edit. "Less than 1 values on
        pv:DRUG-000003->pv:start_date" is accurate and useless. Rewriting the
        common constraint types into an imperative is what makes the repair step
        work on a 3B model instead of needing a frontier one.
        """
        target = self.focus_node.rsplit("/", 1)[-1]
        field = self.path.rsplit("/", 1)[-1] if self.path else "record"
        current = f" Current value: {self.value}." if self.value else ""

        directive = {
            "MinCountConstraintComponent": (
                f"{field} is required but is missing or null. "
                f"Find it in the narrative and fill it in."
            ),
            "MaxCountConstraintComponent": f"{field} has too many values; keep exactly one.",
            "InConstraintComponent": (
                f"{field} is not one of the permitted values. {self.message}"
            ),
            "DatatypeConstraintComponent": (
                f"{field} has the wrong type. {self.message} "
                f"Dates must be written as YYYY-MM-DD."
            ),
            "PatternConstraintComponent": f"{field} is malformed. {self.message}",
            "ClosedConstraintComponent": (
                f"{field} is not part of the schema. Remove it. {self.message}"
            ),
        }.get(self.constraint, self.message)

        return f"- {target}.{field}: {directive}{current}"
