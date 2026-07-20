# ontoloop

[![ci](https://github.com/kavya2693/ontoloop/actions/workflows/ci.yml/badge.svg)](https://github.com/kavya2693/ontoloop/actions/workflows/ci.yml)
[![python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue)](pyproject.toml)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

An agent loop that turns adverse drug event narratives into a knowledge graph and
keeps repairing it until a SHACL validator says it is well formed.

The verifier never calls a language model. Most agent harnesses close their loop
by asking a second model whether the first one did a good job, which shares the
generator's blind spots and gives a different answer on every run. Here the stop
condition is a constraint check: cardinality, datatypes, enumerations, patterns,
and SPARQL rules for the things a schema cannot say on its own, like the fact
that a drug cannot cause an event that began before the first dose.

## The result this exists to show

20 synthetic cases, run locally on CPU. Two columns, because they disagree.

| arm        | conformance | field accuracy | p50 latency | output tokens |
|------------|-------------|----------------|-------------|---------------|
| small (3B) | 0%          | 71.0%          | 9.2 s       | 3,300         |
| large (14B)| 65%         | **85.5%**      | 27.2 s      | 3,693         |
| small+loop | **85%**     | 78.5%          | 19.0 s      | 7,971         |
| large+loop | 80%         | 83.5%          | 31.6 s      | 5,826         |

A 3B model that could not produce a single valid record on its own produces 17
of 20 once a verifier tells it what is wrong, beating a model nearly five times
its size in less wall-clock time.

**And the loop makes factual accuracy worse, not better.** Adding repair to the
large model moved accuracy from 85.5% down to 83.5%. Case by case it improved
accuracy on **zero of twenty** and damaged it on three.

That is not a bug in the implementation. A constraint-guided repair can only
optimise for what the constraints measure. Asked to fill a missing `start_date`
it cannot find in the narrative, a model supplies a plausible one, and a
plausible date satisfies `MinCount` and `xsd:date` perfectly. SHACL rejects
`severity: "very bad"` because the ontology enumerates the legal values; it
cannot reject `severity: "mild"` on a narrative that says "requiring hospital
admission", because that is a claim about the world rather than about the schema.

**The loop buys structural validity and pays for it in correctness.** If you
want valid records, use the small model with the loop. If you want correct ones,
use the large model without it. Full analysis is in
[benchmarks/results.md](benchmarks/results.md).

## How the loop works

```
narrative
   |
   v
extract (phi4)  ->  RDF graph  ->  SHACL validate
                                        |
                        conforms? ------+------ violations
                            |                       |
                          stop          rewrite violations as imperatives
                                                    |
                                        repair (llama3.2) -> back to validate
```

It stops on one of three conditions:

- **conformant** — zero violations
- **budget_exhausted** — four repair rounds spent
- **no_progress** — two consecutive rounds without reducing the violation count

The loop keeps the record with the fewest violations it has seen, not the most
recent one. A repair that makes things worse is discarded, which is what stops a
small model from drifting further from valid across rounds. See
[ADR 3](docs/adr/0003-keep-the-best-graph.md).

## What made the repair step work

The first version did not work at all on a 3B model: every case that failed on a
missing field failed again after repair. The cause was not model capability.
SHACL's message for a missing required field reads

```
Less than 1 values on pv:DRUG-000003->pv:start_date
```

which is correct, and useless to a model being asked to make an edit. Rewriting
the common constraint types into imperatives —

```
- DRUG-000003.start_date: start_date is required but is missing or null.
  Find it in the narrative and fill it in.
```

— plus serialising the record with nulls left in, so the hole is visible, took
those cases from stalling to converging in a single round. The detail is in
[ADR 2](docs/adr/0002-two-model-routing.md).

## Running it

Needs [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com).

```sh
ollama pull phi4 && ollama pull llama3.2
make install
make data              # 40 seeded narratives with known ground truth
uv run ontoloop check  # confirms Ollama is up and the models are present
uv run ontoloop run --limit 5
```

Everything runs locally. There is no API key and nothing leaves the machine.

Validate a record without calling any model:

```sh
uv run ontoloop validate data/cases/CASE-000001.json
```

Reproduce the benchmark, which takes about 20 minutes on CPU:

```sh
make bench
```

Web UI, for watching a single narrative go round the loop:

```sh
make serve   # http://localhost:8000
```

Docker, talking to Ollama on the host:

```sh
docker build -t ontoloop .
docker run --rm -p 8000:8000 ontoloop
```

## The data

Real pharmacovigilance narratives are not publicly shareable, so the corpus is
generated: 40 cases from a seeded generator that writes each narrative *from* a
known record. That inversion is what makes scoring possible, since ground truth
exists by construction rather than by annotation.

The narratives are deliberately awkward in the ways real ones are. Dates appear
in four formats. The drug is named by brand in one sentence and by substance in
another. Severity is implied rather than stated. Irrelevant medical history is
mixed in. CI asserts that all 40 ground-truth records validate against the
shapes, so a schema change that breaks the corpus fails the build.

The generator is not a stand-in for real data and the numbers above should not be
read as though it were. See the caveats in the benchmark.

## Layout

```
ontology/
  pharmacovigilance.yaml   LinkML schema, the source of truth
  generated_shapes.ttl     SHACL generated from it; CI fails if stale
  rules.ttl                SPARQL constraints LinkML cannot express
src/ontoloop/
  verify.py                the verifier; calls no model
  loop.py                  extract, validate, repair, stop
  workers.py               the two model-backed steps
  models.py                record shapes and violation rendering
  graph.py                 payload to RDF
  score.py                 accuracy against ground truth
  trace.py                 per-round JSONL traces
  cli.py                   check, validate, run
scripts/
  generate_cases.py        seeded corpus
  benchmark.py             the three arms
app/                       FastAPI + a single page
docs/adr/                  why the design is the way it is
```

## Tests

```sh
make check   # ruff, mypy, pytest
```

42 tests, 71% line coverage, with the core at 92-100%: verifier 95%, loop 97%,
record models 100%. The suite calls no model at all — the loop tests script the
extract and repair steps with fixed responses, so control flow is tested exactly
and CI needs no GPU, no key, and no Ollama.

The two that matter most:

- `test_validation_is_deterministic` — five runs over the same broken graph must
  agree exactly. If the verifier is not reproducible, no number in this repo
  means anything.
- `test_loop_keeps_the_best_graph_not_the_last` — scripts a repair that improves
  once and then regresses badly, and asserts the regression is not adopted.

## Known limitations

- Conformance is a claim about form. A record naming the wrong drug entirely will
  pass every shape.
- One suspect drug per event. Real ICSRs have several, with a reported causality
  assessment per drug.
- The corpus is synthetic and single-template. It understates real messiness.
- Three of 20 cases end in `no_progress`. When the extractor never saw a field,
  re-reading the narrative does not help it find one, and it will invent one.
- There is no abstain path. A model that cannot find a value guesses, and a
  plausible guess passes the verifier. This is the single biggest gap.
- No dedup or entity resolution across cases, so the graph is a pile of
  independent case subgraphs rather than a connected one.
- Closing the accuracy gap needs things this repo does not have: a controlled
  vocabulary for event terms, a drug dictionary to resolve brand to substance,
  and a way to abstain instead of guessing.

## License

MIT
