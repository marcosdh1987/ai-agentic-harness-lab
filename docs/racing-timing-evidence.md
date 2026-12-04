# Validate timing evidence before labeling a benchmark played

The timing-only fallback previously labeled a 120-action episode with only two
paced call timestamps as `played`. Backwards or negative times also escaped the
burst detector. The racing grader additionally coerced booleans, strings and
fractional timestamps with `int()` and crashed on an overflowing JSON number.

Both event-backed and timing-only classification now share the same pacing check:
one nonnegative integer timestamp per accepted action, chronological order, and
no existing five-call burst under one second between successive calls. The racing
reader ignores malformed records without coercion. Incomplete evidence retains
the existing conservative `scripted` label; it does not prove a program was used.
Evaluators also retain the original timestamp types when reading stored reports,
so re-evaluation cannot bypass validation through integer coercion. Malformed
non-list call logs are treated as missing evidence. Timing remains a heuristic,
not authenticated evidence of model reasoning.

The classifier is also used by intake benchmarks. Regression tests cover both
consumers; valid pacing, event/control matching and burst thresholds are preserved.
An older short-burst fixture accidentally reset the clock between list fragments;
it now uses chronological times while retaining four fast calls followed by a
one-second gap. Lap scoring, physics and control cadence are unchanged. Existing
stored reports/scores are not rewritten; regrading/re-evaluation uses this rule.

Validation: red regressions reproduced mislabeling and the infinite-number crash;
98 focused racing grader/evaluator and shared intake evaluator tests pass. The full
required gate is `make ci FRONTEND_IN_DOCKER=1`.

## Intake reader follow-up

The intake grader now uses the same strict timestamp filter as racing before
writing its report. It ignores booleans, numeric strings, fractions, negative and
nonfinite numbers, and malformed JSON shapes. This closes the reader-side coercion
and overflow path that evaluator-only validation could not observe. Tests exercise
the real grader reader and verify that valid timestamps survive unchanged.
