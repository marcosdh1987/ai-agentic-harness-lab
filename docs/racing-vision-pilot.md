# Racing vision pilot

## Scope

The Racing page now offers **Structured text state** (the default) or **Vision
only · chase camera** for an already loaded LM Studio model. Vision uses the same
authoritative physics, standard 0.2-second actions, action validation and durable
replay as direct text episodes. The physics and five shipped demo checkpoints
are unchanged. This is a direct-gameplay pilot, not a vision variant of the graded
`racing-play-v1` case or a matched-condition leaderboard.

## Run it

For the main development stack, rebuild the API/frontend after pulling using the
normal project build workflow, then start the optional renderer:

```sh
make app-up
make vision-up
```

For the isolated recording studio:

```sh
RACING_STUDIO_DATA_DIR="$PWD/data/tmp/racing-studio" docker compose -p racing-studio -f deploy/compose.racing-studio.yml --profile vision up -d --build --wait
```

Open `/gameplay/racing` (standalone studio: http://localhost:18081/gameplay/racing),
load one vision-capable model in LM Studio, refresh models, select **Vision only**,
and launch it. The application never loads, downloads or switches models. The
capture URL is configured for API and worker as `http://capture:8080`; host-only
operators must explicitly set `HARNESS_LAB_CAPTURE_URL` to their trusted capture
service. An unavailable renderer or a model without advertised vision capability
rejects launch before queueing. `make vision-down` stops the main stack's renderer.
Use the same standalone Compose arguments with `down` to stop that stack.

## Observation and evidence contract

The model receives one PNG (640×360, DPR1, fixed follow camera), static driving
rules, control bounds, cadence and an opaque observation ID. It receives no HUD,
ghosts, privileged numerical position/speed/progress/lookahead, or serialized text
observation. The trusted renderer receives only the authoritative car pose plus
observation identity and tick. It cannot accept arbitrary URLs, code or assets.
Camera positioning is computed directly from the current pose, without prior-frame
smoothing. Rendering never advances simulation or computes scores.

The optional container runs one browser/page/capture at a time, as a non-root user,
with a read-only filesystem, dropped capabilities, no new privileges, 512 MiB RAM,
one CPU, 192 PIDs and a 256 MiB temporary filesystem. Chromium renders only the
baked trusted game page; this service must not be repurposed to browse untrusted
content. Request, response, PNG and operation budgets are bounded. No host port is
published by the Compose service.

Under `data/runs/<episode>/gameplay/`, each accepted captured PNG is written and
flushed before inference to `frames/`; `vision.jsonl` associates its hash/path with
observation ID, tick and renderer metadata. `replay.json` retains decision outcome,
raw action, frame provenance and capture/inference timing, including failed model
calls. Capture failures cannot invent image evidence. Model and renderer identity
are frozen and drift fails closed. Browser version, renderer source hash, graphics
backend, served model settings and model facts remain available for audit. Pixel
identity across different browser builds/hardware is not promised.

## Measurements and limitations

Each vision decision has a 60-second total budget; text retains 30 seconds. A model
episode has a 600-second wall budget, and simulation pauses while deciding. Capture
latency includes capture transport/validation/archive; model identity discovery is
recorded separately per decision and also consumes the total budget. Inference latency measures
the provider call. Percentiles exclude countdown/no-model intervals. Capture and
provider failures remain separately identifiable in decision provenance; neither
is a completed lap. Cancellation takes effect after the current bounded decision.
The table labels modality and reports capture separately from inference.

No corrective retries, text fallback, automatic model loading or paid API fallback
are performed. One image per decision and no conversational history are deliberate
pilot conditions. Human keyboard calibration/reverse, graded vision integration,
frame inspection in the dashboard, throughput/token/error-rate summaries and
matched text-versus-vision experiments are follow-ups. Do not rank mixed demo,
human, scripted, standard and graded data-benchmark conditions together.

## Validation

`make ci FRONTEND_IN_DOCKER=1` checks Python, types/security, frontend compilation,
game/runtime tests, capture boundary tests and governance sync. Focused vision tests
cover image-only payloads, bounded/malformed capture responses, retained evidence
on provider errors/timeouts, timing, preflight and queued renderer drift.

A bounded live Gemma 4 E4B smoke produced three valid image decisions and archived
three PNGs: 13.23 seconds inference and 1.13 seconds capture. It was intentionally
cancelled after three decisions, not a completed-lap benchmark; Gemma was unloaded.
Repeated same-pose capture produced the same hash within the tested container.
A second bounded test exercised the Docker API, queue and worker with the final
identity guard: five applied image decisions, five archived PNGs, 22.71 seconds
inference and 1.16 seconds capture; cancellation finalized its replay and Gemma
was unloaded. A headless browser confirmed the built page defaults to text and
allows selecting vision with its visible image contract. These observations
establish a working image transport, not model driving quality.

The adapter uses the documented [LM Studio OpenAI-compatible interface](https://lmstudio.ai/docs/developer/openai-compat)
and [native model inventory](https://lmstudio.ai/docs/developer/rest/list).
The isolated renderer follows [Playwright's trusted-page container guidance](https://playwright.dev/docs/docker).

## Review follow-ups

Wall-budget exhaustion now has its own `wall_budget_exhausted` outcome and keeps
partial progress labeled `metrics_scope=partial`. Remaining wall time caps each
model decision; late responses never advance simulation, and cancellation wins.
A stop before inference is not a provider attempt. Existing replays retain their
original default serialization.

Fatal capture failures and browser disconnections fail the current decision,
release resources within a bounded allowance and exit nonzero. Docker can then
restart the capture service for a new attempt. This does not retry failed model
calls or switch observation modes. Regression tests cover deadline boundaries,
partial replay verification, bounded shutdown and graceful/fatal shutdown races.
