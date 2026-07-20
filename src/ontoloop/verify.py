"""Deterministic verifier.

No model is called here, ever. A graph is either conformant against the shapes
or it is not, and the same input gives the same answer on every run. That
property is the reason the loop can have an honest stop condition instead of a
second model being asked whether the first model did a good job.
"""

from __future__ import annotations

import functools
from pathlib import Path

from pyshacl import validate
from rdflib import Graph, Namespace
from rdflib.namespace import SH

from ontoloop.models import Violation

ONTOLOGY_DIR = Path(__file__).resolve().parents[2] / "ontology"
SHAPES_FILES = ("generated_shapes.ttl", "rules.ttl")

PV = Namespace("https://ontoloop.dev/pharmacovigilance/")


@functools.lru_cache(maxsize=1)
def load_shapes(ontology_dir: Path | None = None) -> Graph:
    """Merge the LinkML-generated shapes with the hand-written SPARQL rules."""
    directory = ontology_dir or ONTOLOGY_DIR
    shapes = Graph()
    for name in SHAPES_FILES:
        path = directory / name
        if not path.exists():
            raise FileNotFoundError(
                f"missing shapes file {path}; run `make shapes` to regenerate"
            )
        shapes.parse(path, format="turtle")
    return shapes


def _shorten(node: object) -> str | None:
    if node is None:
        return None
    text = str(node)
    return text.rsplit("/", 1)[-1].rsplit("#", 1)[-1] if "/" in text or "#" in text else text


def validate_graph(data: Graph, shapes: Graph | None = None) -> tuple[bool, list[Violation]]:
    """Return (conforms, violations). Violations are sorted for stable output."""
    shapes_graph = shapes if shapes is not None else load_shapes()

    conforms, report_graph, _ = validate(
        data_graph=data,
        shacl_graph=shapes_graph,
        advanced=True,          # required for sh:SPARQLConstraint
        inference="none",       # keep it reproducible; no OWL surprises
        abort_on_first=False,
        allow_infos=False,
        allow_warnings=False,
    )

    violations: list[Violation] = []
    for result in report_graph.subjects(SH.resultSeverity, SH.Violation):
        violations.append(
            Violation(
                focus_node=str(report_graph.value(result, SH.focusNode) or ""),
                path=str(report_graph.value(result, SH.resultPath))
                if report_graph.value(result, SH.resultPath)
                else None,
                message=str(report_graph.value(result, SH.resultMessage) or "").strip(),
                constraint=_shorten(report_graph.value(result, SH.sourceConstraintComponent))
                or "unknown",
                value=str(report_graph.value(result, SH.value))
                if report_graph.value(result, SH.value) is not None
                else None,
            )
        )

    violations.sort(key=lambda v: (v.focus_node, v.path or "", v.message))
    return bool(conforms), violations


def violations_by_constraint(violations: list[Violation]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for violation in violations:
        counts[violation.constraint] = counts.get(violation.constraint, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
