# Bundled racing checkpoints

`checkpoints.json.gz` is a small, versioned demo pack of real verified replay
artifacts. It is included in the repository and API Docker build; a fresh studio
shows it without downloading models or making inference calls.

The pack contains Gemma 4 E4B and Qwen3.5 9B partial model attempts, a Bonsai 27B
attempt, an explicitly SCRIPTED calibration racer, and an operator-recorded human
lap. Model failures and operator cancellations remain explicit. These are visual
checkpoints, not a statistically valid benchmark or a model ranking.

The human lap retains its original standard rules (0.2-second actions and a
117-second driving limit); the model/scripted data recordings use 0.5-second
actions and a 60-second driving limit. The default demo replays each under its own
rules on a common 60 Hz display clock and labels the difference. Ordinary saved
comparisons still require identical conditions. Keyboard calibration and reverse
gear are follow-up work; this recording is not a calibrated human baseline.

The loader checks size bounds, schema, identities, engine fingerprints and full
deterministic replay before installing missing demo files. It never replaces
operator recordings, interrupted journals, saved selections or frozen results.
Raw prompts, credentials, model weights and unrelated run data are not bundled.

The compressed pack is limited to 128 KiB and its expanded JSON to 3 MiB. A change
to the underlying physics requires new verified checkpoints; incompatible builds
fail closed rather than silently changing old trajectories.
