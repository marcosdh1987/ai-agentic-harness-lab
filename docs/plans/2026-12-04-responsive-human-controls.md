# Responsive human controls

Authorized scope: improve human keyboard controls, publish and merge one final PR;
reserve usage for validation/publication. The user can play-test only at the end.
Do not replace the verified human checkpoint without their hands-on validation.
No physics, reverse gear, model cadence or graded condition changes.

## Reference design

Adapt the documented Unity legacy keyboard-axis model: bounded sensitivity and
return-to-neutral gravity, with zero-crossing snap on opposite input. Baseline
steering sensitivity=3 units/s and gravity=3 units/s, snap enabled (the familiar
Unity sample configuration). Throttle/brake/recovery remain immediate digital
inputs. Fixed 60 Hz updates use a timestamped key-edge queue so down/up between
render frames is not lost. Keyboard repeat never controls sensitivity.

Sources retrieved 2026-12-04:
- https://docs.unity.com/en-us/engine/6000.0/manual/input/legacy/class-input-manager
- https://github.com/microsoft/unity-scripting-upgrade/blob/master/UnityProject/ProjectSettings/InputManager.asset
- https://gafferongames.com/post/fix_your_timestep/
- https://developer.mozilla.org/en-US/docs/Web/API/KeyboardEvent/code

## Contract and execution

1. Add a pure versioned human controller with physical WASD/arrow bindings,
   queued timestamped transitions, bounded monotonic input, opposing-key neutral,
   fixed-dt steering, focus/pause resets, and tests for 20/50/100 ms taps across
   30/60/120 render FPS. No third-party runtime dependency or engine rewrite.
2. New default manual profile `responsive`: standard Tidal Ring physics with
   one applied action per tick (60 Hz, max7200 actions). API field
   `input_profile: responsive|standard` defaults to `standard` for old clients.
   Bound payload before persistence; retain old600-action cap for standard.
   Freeze provenance `human-keyboard.v1`, rates3/3, snaptrue, input_cadence_hz60.
3. UI retains explicit legacy standard (5 Hz) and data benchmark (2 Hz) profiles
   for historical conditions; recommended manual mode is responsive. Playback
   reads recorded cadence. Fresh starts/blur/pause/resume do not retain inputs.
4. Standard-world ghosts may replay cadence1 responsive humans or cadence12
   originals against the responsive player; expose mixed cadence as visual only.
   Engine/seed/horizon validation and actual replay verification remain strict.
   Studio matched-condition selection stays strict and old checkpoints unchanged.
5. Run meaningful Node/Python regressions, independent review, full Docker quality
   gate and real headless keyboard/save/replay smoke. Offer user final playtest,
   then finish PR/merge under existing authorization. No model loading needed.

## Final user validation and replacement

The operator confirmed the controls are playable and saved a 15.25-second lap
with all twelve gates and no impacts/recoveries. They explicitly authorized
replacing the human checkpoint, then committing, pushing and merging PR79.
The new real trace retains responsive cadence and frozen provenance; the four
model/scripted references are unchanged. Pack bounds become 256 KiB compressed
and remain 3 MiB expanded, with full deterministic verification.
