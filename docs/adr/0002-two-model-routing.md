# 2. Two models, routed by how bounded the step is

Date: 2026-07-20

## Status

Accepted

## Context

Extraction and repair look like the same task and are not. Extraction reads a
free-text narrative where dates appear in four formats, the drug is named by
brand in one sentence and by substance in another, and severity is usually
implied rather than stated. Repair is handed a JSON record plus an explicit list
of what is wrong with it, including the legal values for each offending field.

Measured on this machine, CPU-only, at temperature 0:

| model        | size | output tok/s |
|--------------|------|--------------|
| llama3.2     | 3B   | 45           |
| qwen2.5-coder| 7B   | 15           |
| phi4         | 14B  | 8            |

phi4 is roughly five times slower per token than llama3.2. Paying that on every
step, including the bounded ones, is waste.

## Decision

`extract_model` defaults to phi4 and `repair_model` defaults to llama3.2. Both
are environment variables and both can be overridden per call, which is what the
benchmark uses to run its three arms.

## Consequences

The first version of the repair step did not work at all on a 3B model. Every
case that failed on a missing field failed again after repair, and the loop
stopped with `no_progress`. The cause was not model capability. SHACL's default
message for a missing required field reads `Less than 1 values on
pv:DRUG-000003->pv:start_date`, which is written for a validation report and
tells a model nothing about what to do. Two changes fixed it:

1. `Violation.as_instruction` rewrites the common constraint types into
   imperatives, so that message becomes "start_date is required but is missing
   or null. Find it in the narrative and fill it in."
2. The repair prompt serialises the record with nulls included. Dropping them
   meant the model was shown a record with no visible hole to fill.

After both, the three cases that previously stalled converged in a single repair
round. The lesson generalises past this project: when a small model cannot act
on a validator's output, the validator's phrasing is worth checking before the
model is blamed.
