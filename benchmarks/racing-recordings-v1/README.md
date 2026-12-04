# Bundled racing checkpoints

`checkpoints.json.gz` is a small, versioned demo pack of real verified replay
artifacts. It is included in the repository and API Docker build; a fresh studio
shows it without downloading models or making inference calls.

The pack contains Gemma 4 E4B and Qwen3.5 9B partial model attempts, a Bonsai 27B
attempt, an explicitly SCRIPTED calibration racer, and an operator-recorded human
lap. Model failures and operator cancellations remain explicit. These are visual
checkpoints, not a statistically valid benchmark or a model ranking.

The human lap is the operator's play-tested responsive recording from 2026-12-04:
15.25 seconds, all twelve gates, zero impacts and zero recoveries. It uses the
`human-keyboard.v1` controller at 60 Hz, standard v1 physics and a 117-second driving
limit. It replaces the earlier 15.73-second coarse-input demo. Model/scripted data
recordings retain 0.5-second actions and a 60-second driving limit. The default
demo replays each at its own cadence and labels the difference. Ordinary saved
comparisons still require identical conditions; this mixed demo is visual practice,
not a matched-condition ranking. S brakes; reverse gear remains separate work.

The loader checks size bounds, schema, identities, engine fingerprints and full
deterministic replay before installing missing demo files. It never replaces
operator recordings, interrupted journals, saved selections or frozen results.
Raw prompts, credentials, model weights and unrelated run data are not bundled.

The compressed pack is limited to 256 KiB and its expanded JSON to 3 MiB. A change
to the underlying physics requires new verified checkpoints; incompatible builds
fail closed rather than silently changing old trajectories.
