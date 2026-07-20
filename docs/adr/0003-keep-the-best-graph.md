# 3. Keep the best graph, not the last one

Date: 2026-07-20

## Status

Accepted

## Context

The obvious loop overwrites its working record with whatever the repair step
returns and stops after N rounds. Watching it run on cases with several
simultaneous violations, that turns out to be a mistake. Asked to fix four
things at once, a small model will often fix two and break a third, and the
record it hands back is worse than the one it was given. Rounds three and four
then repair the damage rather than the original problem, and the loop can finish
further from valid than it started.

## Decision

The loop keeps the record with the fewest violations it has seen. A repair whose
result does not reduce the violation count is discarded outright and the next
round retries from the previous best. Two consecutive rounds with no reduction
end the run with `stop_reason: no_progress`.

## Consequences

The loop is monotonic: violation count never rises across rounds. That is
covered by `test_loop_keeps_the_best_graph_not_the_last`, which scripts a repair
sequence that improves once and then regresses badly, and asserts the regression
is not adopted.

Stalling early also saves real time. On CPU each repair round costs seconds to
tens of seconds, so stopping after two useless rounds instead of running out a
budget of four is a material saving across a corpus. The trade is that a repair
which would have needed to get temporarily worse to get better is cut off. On
this schema that case has not appeared, because the constraints are largely
independent of one another. On a schema with genuinely coupled constraints the
patience setting would need revisiting.
