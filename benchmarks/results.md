# Benchmark

20 synthetic case narratives, seed 20260720, run on an Apple M-series MacBook,
Ollama CPU-only (`num_gpu=0`), temperature 0. Reproduce with `make bench`.

Four arms:

- **small** — llama3.2 (3B), one extraction pass, no repair
- **large** — phi4 (14B), one extraction pass, no repair
- **small+loop** — llama3.2 for both extraction and repair, looping against SHACL
  with a budget of 4 rounds and patience 2
- **large+loop** — phi4 for extraction, llama3.2 for repair, same loop

## Results

| arm        | conformance | field accuracy | p50 latency | total time | output tokens | model calls |
|------------|-------------|----------------|-------------|------------|---------------|-------------|
| small      | 0 / 20 (0%) | 71.0%          | 9.2 s       | 185 s      | 3,300         | 20          |
| large      | 13 / 20 (65%) | **85.5%**    | 27.2 s      | 547 s      | 3,693         | 20          |
| small+loop | **17 / 20 (85%)** | 78.5%    | 19.0 s      | 436 s      | 7,971         | 45          |
| large+loop | 16 / 20 (80%) | 83.5%        | 31.6 s      | 744 s      | 5,826         | 31          |

Conformance is the share of records that pass every SHACL shape. Field accuracy
is the mean share of the ten scored fields matching ground truth, over all 20
cases regardless of whether they conformed.

## What the numbers say

**The loop does what it was built to do.** A 3B model that could not produce a
single valid record on its own produces 17 of 20 once a verifier tells it what
is wrong. That is a jump from 0% to 85%, and it beats the 65% of a model nearly
five times its size, in 20% less wall-clock. All 17 successes were rescued by
repair; none were clean on the first pass.

**Conformance is not correctness, and the gap is the point.** The loop lifted
accuracy from 71.0% to 78.5%, which is real but far smaller than the conformance
jump, and it stays below the large model's 85.5%. Among the 17 records that
passed every shape, mean accuracy was 80% — one field in five was still wrong in
a record the validator called clean.

The reason is structural. SHACL can only reject what the ontology describes. It
knows `severity` must be one of five values, so it catches `"very bad"`. It does
not know which of the five the narrative actually supports, so a confident
`"mild"` where the text says "requiring hospital admission" passes untouched.

The wrong-field breakdown shows this directly:

| field            | small | large | small+loop |
|------------------|-------|-------|------------|
| drug.start_date  | 20    | 2     | 4          |
| event.onset_date | 14    | 7     | 15         |
| drug.drug_name   | 11    | 4     | 10         |
| event.severity   | 8     | 2     | 9          |
| event.term       | 2     | 10    | 3          |

`drug.start_date` is where the loop earns its keep: the small model omitted it in
all 20 cases, which is a `MinCount` violation, which is exactly the kind of thing
a constraint can name. It drops to 4. Meanwhile `drug.drug_name` barely moves,
because naming the brand instead of the substance produces a perfectly valid
string, and `event.severity` gets slightly *worse*, because a model rewriting a
record to fix one field will sometimes disturb another the validator cannot see.

The large model has its own signature failure: it is the worst of the three at
`event.term`, wrong 10 times out of 20, because it normalises verbatim terms into
MedDRA-style preferred terms nobody asked for. That is a case for constraining it
with a controlled vocabulary rather than for a bigger model.

**Cost.** The loop spends 2.4x the output tokens of a single pass, because a
failed extraction is paid for and then paid for again during repair. It is still
faster in wall-clock than the large model, because 45 calls to a 45 tok/s model
beat 20 calls to an 8 tok/s one. On hosted inference the arithmetic would flip
toward whichever has the lower per-token price, and the loop's token multiplier
would matter more than it does here.

**Where it fails.** Three cases ended in `no_progress`: two rounds of repair
without reducing the violation count, so the loop stopped rather than burning its
budget. In each, the small model had dropped a field it could not locate in the
narrative and re-reading the narrative did not help it find it. A loop cannot
manufacture information that the extractor never saw.

## The fourth arm, which did not do what was expected

The three-arm result suggested an obvious best-of-both: extract with the large
model, repair with the cheap one. It was run expecting it to win on both axes.
It did not.

Conformance went from 65% to 80%, as expected. Accuracy went from 85.5% **down**
to 83.5%.

Case by case, against the same model without the loop:

| effect of adding repair to phi4 | cases |
|---------------------------------|-------|
| accuracy improved               | **0** |
| accuracy unchanged              | 17    |
| accuracy got worse              | 3     |

The repair step did not improve factual accuracy on a single case out of twenty,
and damaged it on three. Thirteen of the twenty records conformed on the first
pass and were never touched. Of the seven that did not, three were repaired into
validity and four stalled at `no_progress`.

This is the clearest statement of the whole result. **The loop buys structural
validity and pays for it in factual accuracy.** It is not a general quality
improvement, because a constraint-guided repair can only optimise for the thing
the constraints measure, and every edit it makes to satisfy a shape is an edit
made without regard to whether the new value is true. Asked to fill a missing
`start_date`, a model that cannot find one in the text will supply a plausible
one, and a plausible date satisfies `MinCount` and `xsd:date` perfectly.

## Honest read

If you need records that are structurally valid, the loop plus a small model is
the better buy: 85% conformance at 19s and a 3B model. If you need records that
are factually right, use the large model without a repair step, and accept 65%
conformance. Adding the loop on top of the large model is the worst of the four
on time and buys validity at the cost of accuracy.

None of the four is good enough to deploy on real safety data. The honest
conclusion is that SHACL is the right tool for the question it answers and the
wrong tool for the question that matters more, and that closing the accuracy gap
needs something this repo does not have: a controlled vocabulary for event terms,
a drug dictionary to resolve brand to substance, and a way to abstain rather than
guess when a field is genuinely absent from the source.

## Caveats

- 20 cases is a small sample. Differences of a few points are noise.
- The corpus is synthetic and generated from a single template family, so it
  understates the messiness of real narratives.
- Ground truth is known by construction, which is exactly what makes scoring
  possible and also what makes the task easier than the real one.
- CPU-only single-machine timings. Relative ordering should hold; absolute
  numbers will not.
