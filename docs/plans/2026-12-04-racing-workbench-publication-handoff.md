# Local racing workbench publication handoff

**Superseded status:** PR76 and PR77 have since merged with their review fixes.
PR78 is the final integration. See [the review integration record](2026-12-04-racing-review-integration.md)
for current sequencing and validation; the publication notes below are historical.

## Published

The user renewed `mmerino-xmartlabs` authorization and approved publication.
[PR78](https://github.com/xmartlabs/sdlc-ml-python-harness-lab/pull/78) is open,
mergeable, and requests Marcos. The mandatory pre-push gate passed. PR76/77 are
explicit dependencies; no prior PR was merged automatically.

## State

Branch: `codex/racing-evaluation-workbench`.

- `c65a2bf`: integrates approved PR76 and PR77 locally.
- `3d8c8a5`: wall-limit evidence, capture-process recovery and intake reader fix.
- `5036400`: metrics/evidence dashboard, precise provider/execution timing and
  descriptive selected-recording groups, with independent review fixes.

All intended source, tests, docs and memory changes are committed locally. The
personal `CONTRIBUTION_IDEAS.local.md` remains untracked and excluded. Generated
model data, screenshots and temporary backups remain ignored under `data/tmp/`.
The temporary shutdown-handoff stash was exported and verified byte-for-byte before
cleanup; its backup is `data/tmp/racing-workbench/shutdown-handoff-stash.patch`.

## Publication boundary

The initial local-only boundary was lifted when the user returned and renewed
GitHub authorization. The task-specific Xmartlabs gh login was verified before
pushing and creating PR78. Do not use the
default Sephora token, browser PR editing, or set Git identity. Correct account:
`mmerino-xmartlabs`; SSH alias: `github-xmartlabs`.

For subsequent publication work, verify the login and refresh main and PR76/77
review/merge status.
Both were approved but still open at the start of this window. If they remain open,
make the dependency clear or wait for their merge; do not present their existing
changes as a new independent PR. Reconcile any new upstream changes and run the
required pre-push gate with `FRONTEND_IN_DOCKER=1` (host npm is absent).

Suggested PR title: **Add auditable racing evaluation metrics and evidence views**.

## Review summary

- Versioned replay analysis, per-decision JSON/CSV and bounded hash-verified frames.
- Explicit wall-limit outcome with retained partial progress; no false provider
  error or invented model attempt. Fatal capture exits allow Docker recovery.
- Precise text HTTP timing, safe optional provider metadata in both modalities,
  and replay-linked worker/creation-to-worker execution evidence.
- On-demand inspector and descriptive condition/configuration groups. Failures
  remain in denominators; incomplete evidence is excluded visibly. No ranking,
  inferred confidence interval or historical score rewrite.
- Preserves v1 physics, control cadence and all five default checkpoints.

## Validation and preview

Full local gate: `make ci FRONTEND_IN_DOCKER=1` — 4,293 Python tests passed,
5 skipped; frontend/game/runtime/capture tests, lint, types, security and sync pass.
Independent reviews were completed; all important findings have regression tests.
Real capture browser termination recovered to healthy via Docker restart.
Gemma text/vision smokes, safe cancellation, image hash/export access, execution
sidecars and selected-recording grouping were exercised through Docker API/worker.
Desktop/mobile headless checks had no JS errors or horizontal overflow at 390px.

Preview: http://localhost:18081/gameplay/racing and
http://localhost:18081/gameplay/racing/comparison.
Stack project: `racing-workbench`; data root: `data/tmp/racing-workbench/appdata`.
No model remains loaded. Docker and LM Studio are left available as requested.
Qwen/Bonsai image checks were skipped by the memory-headroom guard; their live
vision transport remains unverified. These smokes are not completed benchmark laps.

## Next bounded work

Recheck publication/review status first. Keep keyboard calibration/reverse,
graded-harness vision integration and controlled repeated model trials separate.
The second, harder playable game still awaits the user's requirements. See the
[measurement contract](../racing-evaluation-workbench.md) and
[execution plan](2026-12-04-racing-evaluation-workbench.md) for remaining limits.
