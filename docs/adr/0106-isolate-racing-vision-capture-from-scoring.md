# ADR-0106: Isolate racing vision capture from scoring

## Status

Accepted for the direct-gameplay vision pilot.

## Context

Text racing observations expose privileged road/car state. A vision condition must
use images while preserving the same authoritative simulation, action validation,
replay evidence and bounded resource use. Loading Chromium into the API or worker
would couple rendering failures and browser memory to scoring.

## Decision

Use an optional, private Docker capture service that serves only a baked trusted
scene and accepts bounded authoritative poses. Freeze a 640×360 follow-camera PNG
without HUD or ghosts. Archive images before inference, link them to observation
IDs and hashes, and record renderer/browser/backend and model provenance. Reject
drift rather than silently continue a different condition. Keep capture and model
latency separate. Text remains default; vision has no fallback or model loading.

## Consequences

The pilot needs an additional bounded container and a loaded vision model. Image
input works through LM Studio's existing OpenAI-compatible transport, while native
inventory supplies capability and instance checks. This does not yet make arbitrary
OpenAI-compatible providers or coding harnesses vision-capable. Cross-hardware
pixels and performance need explicit experimental control. Graded-case integration,
comparison eligibility and richer metrics are subsequent reviewable changes.

See [the operating contract and validation](../racing-vision-pilot.md).
