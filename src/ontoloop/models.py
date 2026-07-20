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
        target = self.focus_node.rsplit("/", 1)[-1]
        field = self.path.rsplit("/", 1)[-1] if self.path else "record"
        got = f" (current value: {self.value})" if self.value else ""
        return f"- {target}.{field}: {self.message}{got}"
