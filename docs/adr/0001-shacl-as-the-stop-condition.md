# 1. SHACL is the stop condition, not a judge model

Date: 2026-07-20

## Status

Accepted

## Context

The loop needs to answer one question after every round: is this record good
enough to stop? Almost every agent harness I looked at answers it by asking a
second language model whether the first one did a good job. That is circular in
a way that gets glossed over. The judge shares the generator's failure modes,
its verdict is not reproducible across runs, and there is no way to tell a
regulator, or an interviewer, what the acceptance criterion actually was.

The records here are individual case safety reports. They have a real schema
with real constraints: severity is drawn from a fixed vocabulary, an event
cannot begin before the drug that allegedly caused it was administered, and a
fatal outcome is incompatible with a mild severity. These are decidable. Nothing
about them requires judgement.

## Decision

The verifier is pySHACL running against a shapes graph, and it never calls a
model. The loop stops when the graph conforms, when the round budget is spent,
or when violations stop falling.

The shapes come from two places. Cardinality, datatypes, ranges, patterns and
enumerations are generated from `ontology/pharmacovigilance.yaml` by the LinkML
SHACL generator, so the schema stays the single source of truth. The cross-field
rules that LinkML cannot express live in `ontology/rules.ttl` as
`sh:SPARQLConstraint`, and CI fails if the generated file drifts from the schema.

## Consequences

Validation is deterministic: the same graph produces the same violations, in the
same order, on every run. That is what makes the benchmark numbers mean anything
and it is why `test_validation_is_deterministic` exists.

The cost is coverage. SHACL can only reject what the ontology describes. A
record naming the wrong drug entirely will conform, because "wrong drug" is not
a constraint violation. Conformance is a claim about form, not about truth, and
the benchmark reports accuracy against ground truth separately for exactly this
reason. Anyone reading only the conformance column is being misled, which is why
both columns are in the README table.

`sh:closed true` on every node shape does more work than expected. It catches
invented properties, so a model that decides to add a `causality_score` field is
rejected instead of quietly having the field dropped by the loader. The loader
had to be changed to forward unknown properties into the graph for this to work
at all; before that fix it was laundering hallucinations into clean reports.
