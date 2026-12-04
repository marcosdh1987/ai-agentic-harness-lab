# Racing evaluation workbench — local implementation plan

## Scope and baseline

Authorized on 2026-12-04: continue text/vision racing, evaluation data, dashboard
and bounded robustness work. Create and commit on a local branch; do not push or
open a PR until the user returns and renews Xmartlabs authorization. Target roughly
90% consumed usage, retaining capacity for validation/handoff. Do not spend usage
merely to reach the threshold. Keep one local model loaded at a time; Qwen3.8 is
excluded. The second game awaits requirements and is outside this milestone.

Branch: `codex/racing-evaluation-workbench`, integrating approved, still-open PR76
and PR77. Upstream remains PR73. Preserve the five demo checkpoints and v1 physics.
Retain the prior shutdown handoff and personal untracked contribution notes.

## Ordered milestones

1. **Review follow-ups (executor):** test-first fixes for explicit wall-budget
   termination with retained partial progress and no false provider error;
   bounded capture-process exit/restart after fatal browser failure, without
   retrying a failed decision; strict intake timestamp parsing. Commit after
   targeted tests and review. No physics or condition changes.
2. **Measurement contract (planner/executor):** add a versioned, pure replay
   analytics projection with decision/provider-call denominators, outcome and
   failure-stage counts, simulated coverage, latency sample counts/percentiles,
   capture/identity/inference separation, token coverage and immutable condition
   provenance. Missing data remains null. Preserve official results vs partial
   snapshots. Never claim tick-weighted or true peak speed from decision samples.
3. **Evidence API and exports (executor):** authenticated, bounded per-episode
   analysis JSON and CSV with explicit units/definitions, safe archived-frame
   access linked through replay metadata, no arbitrary paths. Old recordings
   remain readable; corrupt/missing artifacts fail clearly. Test API boundaries.
4. **Dashboard (executor):** a per-episode results/decision inspector on the Racing
   page; modality/condition labels, sample counts, partial/failure outcomes,
   frame evidence and export links. Separate visual ghost comparisons from
   matched benchmark eligibility. Preserve existing driving/ghost controls.
5. **Integration and review (planner):** fake-provider/analytic regression tests,
   full `make ci FRONTEND_IN_DOCKER=1`, bounded real text/image decisions using
   one model at a time, isolated Docker data, headless UI/visual inspection and
   independent reviews. Commit all intended changes locally, exclude generated
   artifacts/personal notes, update docs/memory and leave a publication handoff.

## Acceptance and limits

Every displayed metric has units, denominator, provenance and missing-data rules.
Timeout/provider/capture errors are not completed laps; wall-budget termination
has its own outcome and keeps a labeled partial snapshot. No automatic provider
retry/fallback, model load, paid API use, or matching of incompatible conditions.
Do not expand into physics calibration, reverse, graded vision harness adapters,
statistical model rankings or the next game without a separate bounded design.

## Completed checkpoints

Operational review fixes, replay analytics/evidence API, decision inspector and
bounded descriptive cohort summaries are implemented and independently reviewed.
New text HTTP timing and replay-linked worker/creation-to-worker timing close
measurement gaps without changing physical scores. See the implementation guide
for exact live validation and remaining memory-limited vision checks. Publication
was later authorized after renewed Xmartlabs CLI login; the branch is published
as PR78, with PR76/77 dependencies stated explicitly.
