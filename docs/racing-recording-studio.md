# Racing recording studio

The studio compares saved human, AI and clearly labeled scripted runs. No model
weights, credentials or tested-model recordings are required to try it. Vision is
deferred; this release uses structured text observations only.

## Start with Docker

From the checkout root, with Docker running:

```sh
RACING_STUDIO_DATA_DIR="$PWD/data/tmp/racing-studio" docker compose -p racing-studio -f deploy/compose.racing-studio.yml up -d --build
```

Open http://localhost:18081/gameplay/racing/comparison. The isolated data directory
contains its database and recordings. The standalone Compose file mounts only this checkout, not
sibling repositories or personal credentials. The game runtime stays a non-root,
read-only Alpine/Node image with baked browser assets and a private HTTP engine.
API/worker dependencies stay in their existing application image.

To stop, use the same Compose arguments with `down` in place of `up ...`; omit
`-v` to retain volumes. Never open a live Docker SQLite database from the host.

## Try it without a model

A fresh studio includes a small [checkpoint pack](../benchmarks/racing-recordings-v1/README.md)
with three actual local-model attempts, a SCRIPTED calibration racer and a verified
human lap. Partial attempts and timeouts keep their labels. The human and model
recordings have different input cadences, so this default demo is a visual
comparison rather than a matched-condition benchmark. Existing selections and
frozen model results take precedence. No model needs to be loaded to watch it.

1. Click **Create two SCRIPTED examples**. They are reference controllers, not
   model performances or human recordings.
2. Play the comparison. Switch **Overview camera** / **Follow camera**. The fitted
   overview centers the road with a small margin. Follow initially selects the
   best available valid lap, then unfinished progress; ties use recording ID.
3. Select a driver with the visible selector or number keys 1–8. Your choice stays
   selected when polling refreshes or another car leads. Keys do not intercept
   typing in form fields. Pause, seek and restart share one simulation clock.
4. Open **Drive the course yourself**. Choose standard (0.2s inputs) or data
   benchmark (0.5s inputs) rules. Use WASD/arrows, R to recover, Escape to pause.
   Save the verified run after it ends. A short recording ends explicitly; the
   server never appends invented idle actions.

The game stage also has a camera switch, so overview/follow remains reachable
while driving without scrolling. Pressing **1** while the canvas is focused
selects the follow view for your car. Keyboard calibration and reverse gear are
separate follow-ups; **S** currently brakes and **R** recovers at a checkpoint.
5. Return to the studio, refresh saved recordings and select compatible sources.
   Human/human, human/AI, AI/AI and mixed groups use the same selector, up to eight
   participants. Matching build, environment, seed, cadence and horizon are
   required; incompatible choices are disabled and rejected by the API.

Standard human recordings can also be challenged directly from the driving page,
including recorded humans and models. Data-benchmark human recordings compare
with matching data-benchmark recordings in the studio. Partial recordings freeze
at their final recorded state. No ghost collides with another participant.

## Existing and new model evidence

Model runs remain optional. The driving page uses an already-loaded LM Studio
model. The separate `scripts/racing_comparison.py` CLI preserves explicit frozen
trial conditions, provider settings and provenance. Only one local model should
be loaded at a time. Codex subscription transport has a separate system wrapper;
it is not claimed equivalent to a direct local-model provider. No API billing
fallback or model download is performed.

If the CLI reaches the Codex entry without `--codex-auth`, it leaves that entry
`blocked`. Re-run with the same root and frozen conditions plus `--codex-auth`
to complete it; finalized attempts are retained. Re-running without auth keeps
it blocked. Interrupted `loading`/`running` attempts still require explicit
journal recovery and are never silently retried.

Human recording uploads use the same strict control schema as the standard
driving page. Missing or unknown controls, booleans and out-of-range values are
rejected before simulation or recording creation.

Official trial `current.json` is retained separately from the studio's
`selection.json`. Creating a comparison or examples never overwrites frozen model
results. **Return to current benchmark** clears only the studio selection. Recorded outcomes, simulation times and inference latency remain
separate. A provider failure snapshot is not an official completed task score.

## Validation and artifacts

`make ci FRONTEND_IN_DOCKER=1` runs Python tests, types, security, skill sync,
frontend build and deterministic game/runtime tests. Camera geometry tests cover
landscape/portrait fitting; playback tests cover independent clocks, original and
benchmark recordings, target ranking and eight participants. Integration tests
verify mixed source roles, replay corruption, incompatible rules and exact short
human traces. Visual checks use headless browser screenshots/video; rendering
never advances or scores the simulation. Track geometry, physics and existing
game-creation benchmark tasks are unchanged.

Recordings and visual artifacts belong under ignored `data/` paths. Do not commit
model data, credentials, local databases, videos or personal notes. Deferred
cooking work remains on its earlier checkpoint branch and is outside this PR.
