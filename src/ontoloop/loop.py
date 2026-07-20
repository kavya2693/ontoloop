"""The loop.

extract -> validate -> repair -> validate -> ... until one of three things
happens: the graph conforms, the round budget runs out, or the violation count
stops falling. The third one matters more than it looks. Left alone, a model
asked to fix the same complaint four times will happily rewrite the record four
times and land somewhere worse than where it started, so the loop keeps the
best graph it has seen and returns that rather than the last one produced.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from ontoloop.config import settings
from ontoloop.graph import case_to_graph
from ontoloop.llm import Completion
from ontoloop.models import Case, Violation
from ontoloop.verify import validate_graph, violations_by_constraint
from ontoloop.workers import extract, repair


@dataclass
class Round:
    index: int
    step: str
    model: str
    violations: int
    prompt_tokens: int
    output_tokens: int
    seconds: float
    constraints: dict[str, int] = field(default_factory=dict)

    @classmethod
    def build(
        cls, index: int, step: str, completion: Completion, violations: list[Violation]
    ) -> Round:
        return cls(
            index=index,
            step=step,
            model=completion.model,
            violations=len(violations),
            prompt_tokens=completion.prompt_tokens,
            output_tokens=completion.output_tokens,
            seconds=round(completion.seconds, 2),
            constraints=violations_by_constraint(violations),
        )


@dataclass
class LoopResult:
    case_id: str
    conforms: bool
    stop_reason: str
    rounds: list[Round]
    best_case: Case | None
    best_violations: list[Violation]
    first_pass_violations: int
    started_at: str
    error: str | None = None

    @property
    def total_seconds(self) -> float:
        return round(sum(r.seconds for r in self.rounds), 2)

    @property
    def total_output_tokens(self) -> int:
        return sum(r.output_tokens for r in self.rounds)

    @property
    def llm_calls(self) -> int:
        return len(self.rounds)

    def summary(self) -> dict:
        return {
            "case_id": self.case_id,
            "conforms": self.conforms,
            "stop_reason": self.stop_reason,
            "first_pass_violations": self.first_pass_violations,
            "final_violations": len(self.best_violations),
            "llm_calls": self.llm_calls,
            "total_seconds": self.total_seconds,
            "total_output_tokens": self.total_output_tokens,
            "started_at": self.started_at,
            "error": self.error,
            "rounds": [r.__dict__ for r in self.rounds],
            "remaining": [v.model_dump() for v in self.best_violations],
        }


def run_case(
    narrative: str,
    case_number: int,
    *,
    max_rounds: int | None = None,
    patience: int | None = None,
    extract_model: str | None = None,
    repair_model: str | None = None,
) -> LoopResult:
    budget = max_rounds if max_rounds is not None else settings.max_rounds
    give_up_after = patience if patience is not None else settings.patience
    started = datetime.now(UTC).isoformat()
    case_id = f"CASE-{case_number:06d}"
    rounds: list[Round] = []

    try:
        case, completion = extract(narrative, case_number, model=extract_model)
    except Exception as exc:  # a malformed first pass is a result, not a crash
        return LoopResult(
            case_id=case_id,
            conforms=False,
            stop_reason="extract_failed",
            rounds=rounds,
            best_case=None,
            best_violations=[],
            first_pass_violations=-1,
            started_at=started,
            error=f"{type(exc).__name__}: {exc}",
        )

    conforms, violations = validate_graph(case_to_graph(case))
    rounds.append(Round.build(0, "extract", completion, violations))

    first_pass = len(violations)
    best_case, best_violations = case, violations
    stalled = 0

    for index in range(1, budget + 1):
        if conforms:
            return LoopResult(
                case_id,
                True,
                "conformant",
                rounds,
                best_case,
                best_violations,
                first_pass,
                started,
            )

        try:
            case, completion = repair(best_case, best_violations, narrative, model=repair_model)
        except Exception as exc:
            return LoopResult(
                case_id,
                False,
                "repair_failed",
                rounds,
                best_case,
                best_violations,
                first_pass,
                started,
                error=f"{type(exc).__name__}: {exc}",
            )

        conforms, violations = validate_graph(case_to_graph(case))
        rounds.append(Round.build(index, "repair", completion, violations))

        if len(violations) < len(best_violations):
            best_case, best_violations = case, violations
            stalled = 0
        else:
            # Keep the better graph. A repair that does not reduce violations is
            # discarded outright, which is what stops the loop from drifting.
            stalled += 1
            conforms = False
            if stalled >= give_up_after:
                return LoopResult(
                    case_id,
                    False,
                    "no_progress",
                    rounds,
                    best_case,
                    best_violations,
                    first_pass,
                    started,
                )

    conforms, best_violations = validate_graph(case_to_graph(best_case))
    return LoopResult(
        case_id,
        conforms,
        "conformant" if conforms else "budget_exhausted",
        rounds,
        best_case,
        best_violations,
        first_pass,
        started,
    )
