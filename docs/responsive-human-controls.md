# Responsive human keyboard profile

The default manual profile now samples and records controls at the existing 60 Hz
simulation tick, replacing coarse sampling for normal human play. This is an input
adapter change: the v1 physics, reverse behavior, model cadences and four model/scripted
reference recordings are unchanged. S/Space brakes; R recovers.

## Established controller pattern

The steering axis follows Unity's documented sensitivity/gravity/snap model, using
the familiar 3 units/second sensitivity and gravity baseline with direction snap.
At 60 Hz, a held direction changes steering by 0.05 per tick; full steering and
release each take about one third of a second. Opposite input snaps through zero.
Throttle, brake and recovery remain immediate digital controls. This is a baseline
for final play-testing, not a claim of universally optimal vehicle tuning.

Timestamped physical-key transitions are queued and consumed at fixed tick
boundaries, so a tap arriving and ending between render callbacks is retained.
The fixed-step accumulator follows Gaffer's clock pattern. Reset, key edges and
updates share the callback-execution monotonic clock, not an older shared rAF
callback timestamp. Key repeat never determines steering pressure. Focus loss,
pause/resume and restarts clear keys and steering; a timing stall over 250 ms pauses
instead of applying stale catch-up input. Typing and modified shortcuts stay out
of the game controller. Camera shortcuts remain available while the canvas has focus.

Sources retrieved 2026-12-04:

- [Unity Input Manager](https://docs.unity.com/en-us/engine/6000.0/manual/input/legacy/class-input-manager): sensitivity, gravity and snap semantics.
- [Microsoft Unity sample configuration](https://github.com/microsoft/unity-scripting-upgrade/blob/master/UnityProject/ProjectSettings/InputManager.asset): existing 3/3/snap keyboard-axis configuration.
- [Gaffer: Fix Your Timestep](https://gafferongames.com/post/fix_your_timestep/): fixed simulation steps independent of rendering.
- [MDN KeyboardEvent.code](https://developer.mozilla.org/en-US/docs/Web/API/KeyboardEvent/code): physical-key bindings.

No Unity code or runtime dependency is copied into this project; the small adapter
implements the documented pattern in the existing JavaScript loop.

## Recording and comparison contract

`POST /api/gameplay/racing/human` accepts `input_profile: responsive|standard`.
Omitting it preserves the original standard client contract (at most 600 actions,
12 ticks/action). Responsive accepts at most 7200 actions, one tick/action, with
strict finite controls before creating artifacts. Its frozen provenance records
`human-keyboard.v1`, sensitivity/gravity 3, snap true and input cadence 60 Hz.
Server re-simulation records exactly the controls applied by the browser.

Legacy 5 Hz standard and 2 Hz data benchmark profiles remain explicit options for
historical conditions. Playback uses its original recorded cadence. Ghosts preserve
their own 1- or 12-tick intervals; mixed human/ghost cadence is labeled visual-only.
Engine, seed, horizon and ordinary replay verification remain strict. Studio
matched-condition selectors do not silently mix different control bandwidths.

The user play-tested this controller, confirmed it is playable, and explicitly
authorized replacing the old human reference with their newly saved lap:
`race-7af1440961834867bf30`, 15.25 seconds, twelve gates, no impacts or recoveries.
Only this real verified human trace replaces the old human entry. Four model/
scripted entries remain unchanged. The complete pack is about 200 KiB compressed,
with strict 256 KiB compressed / 3 MiB expanded bounds. Existing operator files and
selections are never overwritten. Synthetic calibration traces are not bundled.

## Validation

Pure Node timelines exercise 20/50/100 ms taps across 30/60/120 render FPS and verify
identical controls and moving physics. Other cases cover axis response, opposite
keys, release/reset, bounded queue and clock stalls. Backend tests cover profile
bounds, old clients, exact tick replay and strict ghost eligibility. Browser smoke
checks reproduce callback-time skew and confirm its fix. Extended keyboard/
save/watch smoke is limited by software-WebGL frames exceeding the intentional
250 ms stall threshold; visual steering feel requires the final human playtest. Full gate: `make ci FRONTEND_IN_DOCKER=1`.

The complete local CI gate passed: 4312 Python tests passed, 5 skipped, 88%
coverage, plus frontend tests/build, lint, types, security and skill synchronization.
A maximum-length synthetic 7200-action upload saved and fetched successfully
(14.6 MB replay, approximately 3.4 seconds on the local Docker runtime).

The full gate exposed an existing process-group timeout fixture that could spend
its 300 ms budget starting Python before recording its child PID. Its fake
executable now uses a POSIX shell; the production timeout and child-survival
assertions remain unchanged.

Final hands-on validation: the operator confirmed responsive steering is playable
and saved the replacement lap. Bundle tests verify its finish time, cadence and
frozen controller provenance, and reject missing responsive provenance.
