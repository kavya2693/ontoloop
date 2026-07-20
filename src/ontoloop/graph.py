"""Turn an extracted Case payload into RDF the validator can read.

Kept deliberately dumb: it transcribes whatever the model produced, including
nonsense, because the whole point is to let SHACL find the nonsense. The one
thing it does enforce is typing — dates go in as xsd:date so that the temporal
SPARQL rules can actually compare them.
"""

from __future__ import annotations

import re
from datetime import date

from rdflib import RDF, Graph, Literal, Namespace, URIRef
from rdflib.namespace import XSD

from ontoloop.models import Case

PV = Namespace("https://ontoloop.dev/pharmacovigilance/")

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NUMERIC_SLOTS = {"age": XSD.integer, "dose_mg": XSD.float}
_DATE_SLOTS = {"report_date", "start_date", "onset_date"}


def _uri(identifier: str, fallback_prefix: str, seq: int) -> URIRef:
    ident = (identifier or "").strip() or f"{fallback_prefix}-MISSING{seq:03d}"
    return URIRef(PV[ident])


def _literal(slot: str, value: object) -> Literal | None:
    if value is None or value == "":
        return None
    if slot in _DATE_SLOTS:
        text = str(value).strip()
        if _ISO_DATE.match(text):
            try:
                date.fromisoformat(text)
            except ValueError:
                return Literal(text, datatype=XSD.string)
            return Literal(text, datatype=XSD.date)
        # Non-ISO dates stay plain strings so SHACL reports a datatype
        # violation rather than the loader silently dropping the field.
        return Literal(text)
    if slot in _NUMERIC_SLOTS:
        try:
            number: int | float = (
                int(str(value)) if _NUMERIC_SLOTS[slot] is XSD.integer else float(str(value))
            )
        except (TypeError, ValueError):
            return Literal(str(value))
        return Literal(number, datatype=_NUMERIC_SLOTS[slot])
    # Plain literals, not xsd:string-typed ones: pyshacl compares sh:in members
    # term-for-term, and the LinkML generator emits enum values untyped. A typed
    # literal here silently fails every enum check and every SPARQL equality.
    return Literal(str(value))


def _emit(
    graph: Graph,
    subject: URIRef,
    cls: URIRef,
    fields: dict[str, object],
    extras: dict[str, object] | None = None,
) -> None:
    graph.add((subject, RDF.type, cls))
    for slot, value in fields.items():
        literal = _literal(slot, value)
        if literal is not None:
            graph.add((subject, PV[slot], literal))

    # Properties the model invented that are not in the ontology. They have to
    # reach the graph, otherwise sh:closed has nothing to reject and the loader
    # quietly launders a hallucination into a clean report.
    for slot, value in (extras or {}).items():
        literal = _literal(slot, value)
        if literal is not None:
            graph.add((subject, PV[slot], literal))


def case_to_graph(case: Case) -> Graph:
    graph = Graph()
    graph.bind("pv", PV)

    case_uri = _uri(case.id, "CASE", 0)
    _emit(
        graph,
        case_uri,
        PV.Case,
        {"id": case.id, "report_date": case.report_date},
        case.model_extra,
    )

    if case.patient is not None:
        patient_uri = _uri(case.patient.id, "PT", 0)
        _emit(
            graph,
            patient_uri,
            PV.Patient,
            {"id": case.patient.id, "age": case.patient.age, "sex": case.patient.sex},
            case.patient.model_extra,
        )
        graph.add((case_uri, PV.patient, patient_uri))

    for index, event in enumerate(case.events):
        event_uri = _uri(event.id, "AE", index)
        _emit(
            graph,
            event_uri,
            PV.AdverseEvent,
            {
                "id": event.id,
                "term": event.term,
                "severity": event.severity,
                "outcome": event.outcome,
                "onset_date": event.onset_date,
            },
            event.model_extra,
        )
        graph.add((case_uri, PV.events, event_uri))

        drug = event.suspect_drug
        if drug is not None:
            drug_uri = _uri(drug.id, "DRUG", index)
            _emit(
                graph,
                drug_uri,
                PV.DrugAdministration,
                {
                    "id": drug.id,
                    "drug_name": drug.drug_name,
                    "dose_mg": drug.dose_mg,
                    "route": drug.route,
                    "start_date": drug.start_date,
                },
                drug.model_extra,
            )
            graph.add((event_uri, PV.suspect_drug, drug_uri))

    return graph
