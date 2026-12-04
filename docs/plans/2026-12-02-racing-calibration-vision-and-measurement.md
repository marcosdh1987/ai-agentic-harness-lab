# Racing calibration, vision and measurement implementation plan

**Goal:** make racing playable for humans and a reproducible, well-instrumented
benchmark for text-only and vision-only models, with useful comparisons.

**Architecture:** retain the authoritative deterministic engine and independent
replay grading. Separate human input capture, model observations/transports,
rendering, measurement and presentation. Version every change that changes the
task, observations, controls or metric meaning; preserve historical recordings.

**Stack:** existing Python/FastAPI/Celery, Pydantic, Node ESM physics/runtime,
React/Three.js, Docker, and existing experiment/score infrastructure. Verify
provider image APIs against their official documentation when implementing them.

**Status:** planning only, 2026-12-02. Recording-studio PR #73 merged at
`ddde90d0386f3dbea9fe18d9f552f0b492ee468b`. No calibration or vision implementation
is authorized by merely reading this plan. Continue when the user resumes work.

## Resume checklist

- [ ] Read `memory/context.md`, `memory/learnings.md` and governance first.
- [ ] Preserve this uncommitted plan/memory update before switching branches.
  Fetch upstream and inspect current main; do not implement on the merged PR
  branch. Create a new `codex/` branch only when the user requests implementation.
- [ ] Verify `gh api user` reports `mmerino-xmartlabs`. The task's authorized CLI
  config was `/private/tmp/harness-lab-gh-xmartlabs`; unset inherited
  `GITHUB_TOKEN` and `GH_TOKEN` when using it. It may need renewal after cleanup.
  Use `gh` and Git for GitHub operations, never desktop PR editing.
- [ ] Check shared five-hour usage/reset time and choose one bounded PR. Reserve
  capacity for tests, review, commit, push, CI and handoff. Do not spend a window
  implementing this entire roadmap or promise automatic resumption.
- [ ] Inspect Docker/LM Studio status. Run one available local model at a time;
  discover exact serving IDs. Qwen3.8 27B remains excluded until the user lifts it.
- [ ] Select PR 1 below as the next implementation. Reproduce the input defect,
  write regression tests, and freeze that PR's design before production edits.

## Established baseline and limits

- The merged studio includes overview/follow cameras, independent ghosts,
  selection/playback controls and a 45,129-byte default checkpoint pack.
- Pack: actual Gemma 4 E4B, Qwen3.5 9B and Bonsai 27B partial drives, an explicitly
  SCRIPTED calibration racer, and the user's verified human lap (15.7333 s,
  12 gates, zero impacts/recoveries). Partial model attempts are not full trials.
- Human checkpoint: standard 0.2 s actions; model/scripted data samples: 0.5 s.
  Their mixed default display is visual evidence, not a matched benchmark.
- Data-mode keyboard sampling misses taps between 0.5 s boundaries and holds
  captured A/D at full steering for an entire interval. Keyboards measure duration,
  not pressure. S currently brakes; R recovers. Calibration/reverse were explicitly
  deferred from the merged PR.
- Installed vision-capable models: Gemma 4 E4B GGUF Q4_K_M, Qwen3.5 9B GGUF
  Q4_K_M, Bonsai 27B MLX 2bit. Vision inference through the lab is unverified.
- Bonsai initially exceeded LM Studio's dynamic RAM ceiling by about 60 MB.
  Temporarily stopping only the disposable test API/worker allowed loading.
  It needed a longer decision timeout than the initial 25 s smoke budget.
  Preserve such settings and exclusions; do not silently weaken memory guards.
- Existing pack verification permits float-only roundoff up to absolute `1e-9`
  after checking real engine state; integers, structure, events and fingerprints
  remain strict. Do not weaken ordinary replay verification to fix portability.
- The circuit is fixed across seeds. Repetitions measure variability on this
  track; they do not establish general planning/reasoning or scenario diversity.

## PR 1 — Responsive, reproducibly recorded human controls

**Files:** `frontend/src/pages/Racing.tsx`, `frontend/src/pages/Racing.css`,
new `frontend/src/gameplay/humanControls.mjs` and `.d.mts`/`.test.mjs`,
`src/harness_lab_app/gameplay/api.py`, `recordings.py`, `racing_service.py`,
their tests under `tests/harness_lab_app/gameplay/`, and the studio runbook.

- [ ] Reproduce missed taps and full-interval oversteer with timestamped key events.
  Test 20/50/100 ms taps at several points inside a model decision interval.
- [ ] Define a distinct responsive-human input profile: capture at simulation
  tick boundaries, record the exact applied controls and declared cadence, and
  retain the existing 2 Hz model condition. Frame rate must not change physics.
- [ ] Add bounded, time-based steering rise/release smoothing, not key-repeat or
  keyboard-pressure sensitivity. Measure response and publish the frozen tuning
  values; avoid selecting values solely because one drive felt better.
- [ ] Add red tests for taps, opposing keys, release, blur/pause/resume, input-field
  exclusion, camera switching and replay of the applied controls. Verify the same
  input timeline at 30/60/120 render FPS gives equivalent simulation results.
- [ ] Implement the controller separately from physics. Update upload bounds and
  schemas for the explicit human profile; reject nonfinite/out-of-range controls
  and excessive payloads before creating artifacts.
- [ ] Keep human cadence/controller provenance visible. Different input bandwidth
  must not silently enter a matched-condition model ranking.
- [ ] Manually test short corrections and recovery in the browser, then have the
  user validate playability before publishing a replacement human reference.
- [ ] Run focused Node/Python tests, `make ci FRONTEND_IN_DOCKER=1`, independent
  review and a real Docker/browser smoke. Keep existing default v1 replays valid.

**Done:** short taps register, steering changes progressively, no stuck keys, and
server re-simulation exactly reproduces the recorded human trajectory.

## PR 2 — Versioned reverse gear and calibration evidence

Keep this separate if it would prevent PR 1 finishing within a usage window.

**Files:** versioned physics module beside `frontend/src/gameplay/racing.mjs`,
`game-runtime/games.mjs`, runtime bridges, `gameplay/racing.py`, contracts,
physics/replay tests and a new ADR under `docs/adr/`.

- [ ] Preserve v1 engine selection before changing physics. A v1 recording must
  select its original executable rules, or fail clearly; never replay it as v2.
- [ ] Define S/down as braking while moving forward, then reverse after stopping;
  define reverse speed/acceleration bounds and transitions explicitly. Keep R as
  recovery. Review the design with the user before implementing engine changes.
- [ ] Test forward/brake/reverse transitions, repeated recovery, reversing through
  gates/start, barriers and finish conditions. Reverse cannot award fake progress.
- [ ] Add controlled steering/acceleration/braking calibration scenarios with
  quantitative outputs, plus browser checks on desktop and a smaller viewport.
- [ ] Version benchmark conditions and fingerprints. Collect new v2 fixtures only
  after calibration; retain the original default pack and historical scores.

**Done:** a playable reverse-capable profile with frozen rules and no retroactive
changes to v1 benchmark evidence.

## Measurement contract — define before adding dashboard numbers

Reuse `gameplay/contracts.py`, `runner.py`, `replay.py`, `comparison.py`,
`racing_play.py`, `evaluation.py`, `score_service.py` and `statistics.py`.
Persist immutable trial/decision measurements first; derive dashboard aggregates.
Version units, denominators, definitions and missing-data behavior.

| Reading | Definition / denominator |
| --- | --- |
| Completion | Valid ordered lap within the declared simulated horizon; terminal alone is insufficient |
| Finish time | Actual finish tick after countdown / tick rate; absent for unfinished attempts |
| Progress | Ordered gate/course progress below 1 for unfinished attempts; no straight-line shortcut |
| Speed | Tick-end m/s; tick-weighted mean and peak, excluding countdown; retain finishing-tick semantics |
| Control errors | Invalid model decisions / actual model decision attempts; expose numerator and denominator |
| Driving errors | Debounced impacts, off-track seconds/share, recoveries; define severity separately |
| Inference latency | Per actual provider call, median/p95 with sample count; exclude scripted countdown |
| End-to-end time | Wall time plus separate queue, loading, capture/encode, inference and replay costs |
| Resources/cost | Model/quantization, requested/served configuration, tokens and reported/measured cost; unavailable stays null |
| Validity | Provider error, timeout, cancellation, infrastructure error and replay mismatch remain distinct outcomes |

Record run/episode/experiment linkage, parent trial on retries, engine/controller/
renderer/metric versions, image settings, prompt hash, seed, observation mode,
action cadence, horizon, decision/wall budgets, harness, model/provider and relevant
hardware/runtime facts. Show whether facts are requested, reported or measured.
Keep pre-failure snapshots inspectable without treating them as completed scores.

## PR 3 — Metric completeness and result presentation

**Files:** the measurement modules above; `frontend/src/pages/RacingComparison.tsx`,
`RunDetail.tsx`, `LocalResults.tsx`, `Experiments.tsx` only where they own the data;
existing racing score components and corresponding tests.

- [ ] Audit existing persisted fields against the measurement contract before
  creating duplicates. Document additions and old-record compatibility.
- [ ] Add analytic-trajectory tests for speed weighting, countdown exclusion,
  finish tick, denominator-zero cases, percentiles and missing/error outcomes.
- [ ] Build per-trial and per-decision views: driving outcomes, control validity,
  latency/capture cost, resources and provenance. Provide exportable JSON/CSV with
  schema/version and explicit inclusion/exclusion reasons.
- [ ] Split matched-condition benchmark results from mixed demo playback.
  Separate completion rate, conditional finish-time distribution and failure mix;
  never rank only surviving finishers without displaying exclusions.
- [ ] Report repetitions/sample sizes and uncertainty. Pair matched seeds/cases;
  do not label a single partial checkpoint as evidence of model superiority.
  One fixed circuit supports track-specific conclusions only. Audit existing
  statistical assumptions before reusing intervals for a new outcome.
- [ ] Add synchronized replay-linked plots for speed, progress, steering, lateral
  error and decision latency. Show nulls and partial coverage as gaps, not zeros.

**Done:** every displayed number has a definition and provenance, and exports can
reproduce aggregates from preserved trial measurements.

## PR 4 — Reproducible frame capture and image transport

**Files:** new `src/harness_lab_app/gameplay/frame_capture.py` and
`vision_policy.py`, tests under `tests/harness_lab_app/gameplay/`, versioned
renderer code alongside `frontend/src/gameplay/racingScene.ts`, and an isolated
Docker capture service/adapter as needed. Extend `gameplay/lmstudio.py` through
existing boundaries rather than embedding capture in the physics engine.

- [ ] First deliver a no-inference capture fixture: fixed simulation tick, camera,
  resolution, pixel format, HUD policy and renderer version. Render without
  advancing time. Hash and archive frames with tick/observation identity.
- [ ] Keep the slim authoritative game runtime separate from browser/renderer
  dependencies. Test software rendering and resource limits on Marcos's hardware;
  record backend/version and render differences rather than claiming pixel identity.
- [ ] Add an image-capability preflight and one tiny request against an available
  local model. Inventory vision badges alone do not prove the serving path works.
- [ ] Send image content through the selected provider's documented API, request
  bounded structured actions, and retain raw replies/usage/finish reason. No hidden
  retries, model downloads, provider substitution or paid API fallback.
- [ ] Test transport with a fake HTTP server, including refusal, unsupported image
  input, malformed/truncated responses, timeout, cancellation and frame budgets.
  Then run one bounded real-model smoke; unload only the instance the test loaded.

**Done:** a frozen frame reaches a supported provider and yields a validated action,
with capture and inference costs measured separately and no hidden state attached.

## PR 5 — Vision-only racing condition and scientific comparison

**Files:** `gameplay/contracts.py`, `runner.py`, vision adapter/capture modules,
case profile/manifest and hidden grader, provider/capability preflight, guided
model/case selection UI, run/experiment result surfaces and tests.

- [ ] Define separate `structured-text` and `vision-only` observation conditions.
  A combined image+state condition, if later desired, must have its own identity.
- [ ] Vision-only exposes frames, static instructions, action bounds and protocol
  identity. No privileged coordinates, heading error, road lookahead, hidden state,
  grader, engine source or debug overlays through prompts, files, tools or APIs.
  Explicitly decide which human-visible HUD pixels are allowed and freeze it.
- [ ] Fix camera, resolution, image frequency/history and simulation action hold.
  Game time pauses during inference. Define latency/real-time constraints as a
  separate condition rather than silently changing scoring.
- [ ] Test leakage using sentinel hidden-state values and inspection of complete
  provider requests plus accessible files/tools. Test stale-frame/action IDs,
  frame loss, timeout, cancellation and deterministic control replay.
- [ ] Grade with the same independent engine and objective checks, not a visual
  judge. Preserve frames and accepted actions so results remain auditable.
- [ ] Run a small matched pilot on Gemma, Qwen3.5 and Bonsai sequentially, holding
  model/settings, rules, budgets and scenarios fixed across observation modes.
  Declare image-token accounting and unequal provider support explicitly.
- [ ] Add blank/withheld-frame negative controls. The static course may permit
  memorized open-loop driving, so success alone does not demonstrate perception.
  Introduce held-out layouts/obstacles only as later versioned benchmark tasks.
- [ ] Extend dashboard filters and exports to observation/renderer versions,
  sample coverage, error categories and paired uncertainty. Keep demo samples out
  of experimental aggregates unless explicitly enrolled under a frozen design.

**Done:** the normal UI can launch, replay and compare an auditable vision-only
trial, with no text-state fallback and honest support/exclusion reporting.

## Release discipline and scope

For each PR: smallest runnable milestone → meaningful red/green regressions →
required docs/ADR → `make ci FRONTEND_IN_DOCKER=1` → independent review → authorized
commit/push through the Xmartlabs account → `gh` PR update and actual CI results.
Use desktop control only for necessary visual/input checks. Never open the live
Docker SQLite file from the host. Record completed work and the exact next task
in memory when allowance runs low.

The graded-run-to-studio bridge and existing racing played/scripted parsing bugs
remain separate bounded correctness work; do not forget them or fold them into
every PR. Add scenarios and harder tasks after this measurement instrument is
validated. There is no automatic continuation or new scheduled task in this plan.
