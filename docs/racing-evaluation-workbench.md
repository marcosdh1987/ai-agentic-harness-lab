# Racing evaluation workbench

## Scope

This milestone adds a versioned measurement projection and per-decision inspector
to direct text/vision racing and recorded comparisons. It preserves v1 physics,
control cadence, official scoring and the five default ghost checkpoints. It does
not turn mixed ghost playback into a matched-condition model ranking.

## Operational outcomes

`wall_budget_exhausted` is an explicit terminal outcome. The runner limits each
policy call to the lesser of its decision allowance and remaining wall budget,
discards late actions, and keeps partial metrics labeled `metrics_scope=partial`.
A pre-call wall stop is not a model attempt. A real call that times out at that
boundary still counts as an attempt. Cancellation takes precedence and never
advances simulation after the stop. Adapters must honor the supplied I/O timeout;
the runner cannot forcibly interrupt arbitrary Python callbacks.

A fatal capture/disconnection fails the current decision, releases browser
resources within a bounded shutdown allowance and exits nonzero. Docker's existing
restart policy can recover the service for a new attempt. No failed decision is
retried or silently switched to text. Intake's timestamp reader now follows the
strict exact-nonnegative-integer rule already used by racing, including malformed
JSON shapes and overflowing numbers.

## Measurement contract: `racing-analysis.v1`

Analysis is derived from a finalized recording; it does not independently
re-simulate or authenticate the claims in that file. `source` includes a SHA-256 of
canonical replay JSON for reproducible linkage. Original replay files are retained.

- Model-attempt denominators exclude countdown, humans, scripted controllers and
  operational stops. Legacy calls inferred from provider provenance are counted
  explicitly; unknown controllers remain unclassified.
- Invalid-action rate is invalid model replies / model attempts. Provider errors,
  capture/identity failures, timeouts, cancellations and wall limits remain distinct.
  A zero denominator yields null, not zero percent.
- Inference uses separately recorded provider timing when available. Legacy text
  decisions use an explicitly labeled adapter-duration proxy. The inspector shows
  measured and proxy distributions separately; never compare them as equal clocks.
- Capture and identity timings have separate sample counts. A phase that never ran
  is unavailable. Negative/nonfinite/non-numeric or impossible combined phase
  claims are excluded from measured phase statistics and counted as invalid timing
  records. Percentiles use median and nearest-rank p95.
- Complete episode wall, queue, loading and unreported cost remain null. Summed
  adapter time is labeled recorded decision time and is not full wall duration.
- Token totals are provider-reported nonnegative integers, accompanied by sample
  coverage. A missing sample is not a zero-token decision.
- Speed means/maxima are applied-action endpoint samples in m/s, excluding
  countdown intervals. They are not tick-weighted means or true peak driving speed.
- Official metrics and a last-state snapshot are separate. Error/cancel/wall-limit
  snapshots remain partial, even if they contain progress or a finish-shaped value.
- A condition fingerprint includes engine/version, seed, cadence, horizon,
  decision/wall budgets, observation mode and policy protocol. Vision additionally
  includes frame contract, renderer source, browser and graphics backend. Missing
  required facts prevent a fingerprint. Matching is necessary, not sufficient,
  for a controlled experiment: model configuration/hardware and repetitions also
  need deliberate experimental control.

## Read-only API and dashboard

For DB episodes use `/api/gameplay/racing/episodes/<id>`; for studio recordings use
`/api/gameplay/racing/comparisons/episodes/<id>`. Under either prefix:

- `/analysis`: versioned JSON with definitions, summary, provenance and decision rows.
- `/analysis.csv`: decision export with explicit unit columns and blank missing data.
- `/frames/<zero-based-decision-index>.png`: the archived model input, if recorded.

Routes share the application's session gate. JSON, CSV and images are no-store;
CSV text metadata is neutralized against spreadsheet formulas. Recording reads
are bounded to 32 MiB and image reads to 1 MiB. Frame access uses only the selected
recording's validated relative path, rejects symlinks/escapes and verifies PNG
contract plus recorded SHA-256; callers cannot request arbitrary filesystem paths.

Choose **Inspect metrics** on the Racing page or a comparison competitor. Analysis
loads only when opened. Decision rows are paged in groups of 50 and filterable by
outcome. Plots show only the current page and leave gaps for missing evidence.
The selected decision loads at most one archived image. Session expiry, aborts,
selection changes and blob URL cleanup preserve data isolation. JSON and CSV can
reproduce the summary without relying on a chart or screenshot.

## Validation

Test-first operational regressions cover deadline/cancellation precedence, late
controls, old replay compatibility, fatal capture release/termination and intake
reader coercion. Analytics tests cover sample denominators, proxy separation,
countdown exclusion, partial outcomes, source linkage, malformed timing claims
and CSV metadata. Evidence tests verify the session gate and reject corrupt or
absent recordings. They also cover read limits, traversal, symlinks, image hashes
and unavailable frames. Frontend helper
tests cover missing values, gaps, paging and nearest-rank percentiles.

Run `make ci FRONTEND_IN_DOCKER=1`; host npm is not required. Live Docker/API,
renderer restart and model verification results are recorded in the local handoff
once complete. See the [implementation plan](plans/2026-12-04-racing-evaluation-workbench.md).
