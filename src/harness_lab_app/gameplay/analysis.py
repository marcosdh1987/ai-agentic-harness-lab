"""Versioned projections of recorded evidence; never a new scoring engine."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import statistics
from collections import Counter
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from harness_lab_app.gameplay.contracts import Frame, Replay

SCHEMA_VERSION = "racing-analysis.v1"
DEFINITIONS = {
    "model_attempts": "Recorded provider calls, including invalid replies and failed calls; excludes countdown and operational stops. Inferred legacy calls are counted separately.",
    "invalid_action_rate": "Invalid model replies divided by model attempts. Provider/capture failures are separate outcomes, not invalid controls. Null if no model attempts.",
    "inference": "Provider-call seconds when separately recorded; otherwise decision duration is an explicitly labeled legacy proxy. Median and nearest-rank p95 over model-call samples only.",
    "capture": "Recorded capture/transport/validation/archive seconds, excluding identity discovery. Null if not recorded; not zero.",
    "identity": "Recorded model identity discovery seconds. Null if not recorded.",
    "queue": "UTC episode creation-to-worker acceptance difference, including API preflight after creation and broker waiting; not isolated broker latency. Unavailable on a backwards clock.",
    "execution": "Monotonic worker acceptance through replay finalization, including setup and decisions; excludes environment cleanup, sidecar write and final DB commit. Full end-to-end wall time remains unavailable.",
    "decision": "Recorded adapter duration in seconds. Does not include queueing, loading, simulation, storage or complete episode wall time.",
    "speed": "Arithmetic mean and maximum of applied-action endpoint speed samples outside countdown, in m/s. Not a tick-weighted mean or true peak speed.",
    "tokens": "Provider-reported nonnegative integer token totals with sample coverage. Missing samples are not zero; no inferred cost.",
    "snapshot": "Last recorded numerical state, including partial pre-failure progress. Separate from official scored metrics and never evidence of a completed lap by itself.",
    "condition": "Matching this fingerprint is necessary, not sufficient, for a controlled experiment. It includes modality and measurement protocol; visual ghost compatibility alone does not establish benchmark comparability.",
}


def _number(value: Any, *, nonnegative: bool = True) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or (nonnegative and value < 0):
        return None
    return float(value)


def _token(value: Any) -> int | None:
    return value if type(value) is int and value >= 0 else None


def _phase(frame: Frame, key: str) -> float | None:
    value = _number(frame.provenance.get(key))
    return (
        value if value is not None and value <= frame.latency_seconds + 1e-6 else None
    )


def _stats(values: list[float], proxies: int = 0) -> dict[str, Any]:
    ordered = sorted(values)
    return {
        "sample_count": len(values),
        "proxy_sample_count": proxies,
        "total_seconds": sum(values) if values else None,
        "p50_seconds": statistics.median(values) if values else None,
        "p95_seconds": ordered[math.ceil(len(ordered) * 0.95) - 1] if values else None,
    }


def _model_call(frame: Frame, policy: dict) -> tuple[str, str]:
    flag = frame.provenance.get("model_call")
    if isinstance(flag, bool):
        return ("model" if flag else "non_model"), "reported"
    controller = str(policy.get("controller", ""))
    if (
        policy.get("model_call") is False
        or controller.startswith("human")
        or "scripted" in controller.lower()
        or "calibration" in controller
    ):
        return "non_model", "controller"
    # Historical text adapters did not set model_call, but did record the provider.
    if policy.get("provider") or policy.get("requested_model"):
        if (
            frame.outcome == "cancelled"
            and frame.response_text is None
            and not frame.provenance
        ):
            return "non_model", "inferred_operational_stop"
        return "model", "inferred_legacy"
    return "unclassified", "unreported"


def _condition(replay: Replay) -> dict[str, Any]:
    policy = replay.policy_provenance
    controller = str(policy.get("controller", ""))
    mode = policy.get("observation_mode")
    if mode == "structured-text":
        mode = "text"
    if mode is None and str(policy.get("policy_version", "")).startswith(
        "structured-action"
    ):
        mode = "text"
    if controller.startswith("human"):
        mode = "human"
    elif "scripted" in controller.lower() or "calibration" in controller:
        mode = "scripted"
    values = {
        "environment_id": replay.environment_id,
        "environment_version": replay.environment_version,
        "engine_sha256": replay.environment_provenance.get("engine_sha256"),
        "seed": replay.config.seed,
        "tick_rate": replay.config.tick_rate,
        "ticks_per_action": replay.config.ticks_per_action,
        "max_ticks": replay.config.max_ticks,
        "decision_timeout_seconds": replay.config.decision_timeout_seconds,
        "wall_budget_seconds": policy.get("wall_budget_seconds"),
        "observation_mode": mode,
        "policy_version": policy.get("policy_version"),
    }
    required = [
        "engine_sha256",
        "observation_mode",
        "policy_version",
        "wall_budget_seconds",
    ]
    if mode == "vision":
        values.update(
            {
                "frame_contract": policy.get("frame_contract"),
                "renderer_sha256": policy.get("renderer_sha256"),
                "browser_version": policy.get("browser_version"),
                "graphics_backend": policy.get("graphics_backend"),
            }
        )
        required += [
            "frame_contract",
            "renderer_sha256",
            "browser_version",
            "graphics_backend",
        ]
    missing = [key for key in required if not values.get(key)]
    fingerprint = (
        None
        if missing
        else hashlib.sha256(
            json.dumps(
                values, sort_keys=True, separators=(",", ":"), allow_nan=False
            ).encode()
        ).hexdigest()
    )
    return {**values, "fingerprint": fingerprint, "missing_fields": missing}


def analyze_replay(replay: Replay) -> dict[str, Any]:
    """Derive all numbers from the immutable replay, without simulation or I/O."""
    decisions: list[dict[str, Any]] = []
    inference: list[float] = []
    capture: list[float] = []
    identity: list[float] = []
    speeds: list[float] = []
    outcomes: Counter[str] = Counter()
    model_outcomes: Counter[str] = Counter()
    failures: Counter[str] = Counter()
    kinds: Counter[str] = Counter()
    proxy_count = inferred_calls = invalid_timing_records = 0
    tokens: dict[str, list[int]] = {"prompt": [], "completion": []}
    before = replay.initial
    for index, frame in enumerate(replay.frames):
        kind, kind_source = _model_call(frame, replay.policy_provenance)
        kinds[kind] += 1
        outcomes[frame.outcome] += 1
        if frame.outcome != "applied":
            failures[str(frame.provenance.get("failure_stage") or "unreported")] += 1
        phases = {
            key: _phase(frame, key)
            for key in (
                "inference_seconds",
                "capture_seconds",
                "identity_check_seconds",
            )
        }
        invalid_timing = any(
            frame.provenance.get(key) is not None and value is None
            for key, value in phases.items()
        )
        if (
            sum(value for value in phases.values() if value is not None)
            > frame.latency_seconds + 1e-6
        ):
            invalid_timing = True
        if invalid_timing:
            invalid_timing_records += 1
            phases = dict.fromkeys(phases)
        if frame.provenance.get("failure_stage") == "model_identity":
            phases["capture_seconds"] = None
        provider_seconds = capture_seconds = identity_seconds = None
        timing_source = None
        if kind == "model":
            model_outcomes[frame.outcome] += 1
            inferred_calls += kind_source == "inferred_legacy"
            provider_seconds = phases["inference_seconds"]
            if provider_seconds is None:
                provider_seconds = frame.latency_seconds
                timing_source = "decision_duration_proxy"
                proxy_count += 1
            else:
                timing_source = "recorded_provider_phase"
            inference.append(provider_seconds)
            for name in tokens:
                value = frame.provenance.get(name + "_tokens")
                if type(value) is int and value >= 0:
                    tokens[name].append(value)
        # Capture/identity failures can happen without a provider call.
        capture_seconds = phases["capture_seconds"]
        identity_seconds = phases["identity_check_seconds"]
        if capture_seconds is not None:
            capture.append(capture_seconds)
        if identity_seconds is not None:
            identity.append(identity_seconds)
        speed = _number(frame.observation.state.get("speed"))
        speed_sample = (
            speed
            if frame.outcome == "applied"
            and frame.ticks_advanced > 0
            and before.state.get("phase") == "racing"
            else None
        )
        if speed_sample is not None:
            speeds.append(speed_sample)
        decisions.append(
            {
                "index": index,
                "input_tick": before.tick,
                "output_tick": frame.observation.tick,
                "ticks_advanced": frame.ticks_advanced,
                "simulation_seconds": frame.observation.tick / replay.config.tick_rate,
                "race_seconds": _number(
                    frame.observation.state.get("game_time_seconds")
                ),
                "outcome": frame.outcome,
                "decision_kind": kind,
                "kind_source": kind_source,
                "failure_stage": frame.provenance.get("failure_stage"),
                "decision_seconds": frame.latency_seconds,
                "inference_seconds": provider_seconds,
                "inference_source": timing_source,
                "capture_seconds": capture_seconds,
                "identity_seconds": identity_seconds,
                "action": frame.action.controls if frame.action else None,
                "response_text": frame.response_text,
                "sampled_speed_mps": speed_sample,
                "progress": _number(frame.observation.state.get("progress")),
                "lateral_offset_m": _number(
                    frame.observation.state.get("lateral_offset"), nonnegative=False
                ),
                "heading_error_rad": _number(
                    frame.observation.state.get("heading_error"), nonnegative=False
                ),
                "frame_available": isinstance(frame.provenance.get("frame_path"), str),
                "frame_sha256": frame.provenance.get("frame_sha256"),
                "request_sha256": frame.provenance.get("request_sha256"),
                "prompt_tokens": _token(frame.provenance.get("prompt_tokens")),
                "completion_tokens": _token(frame.provenance.get("completion_tokens")),
                "finish_reason": frame.provenance.get("finish_reason"),
            }
        )
        before = frame.observation
    raw_snapshot = before.state.get("metrics")
    snapshot_source = (
        raw_snapshot if isinstance(raw_snapshot, dict) else replay.result.metrics
    )
    snapshot = {
        key: number
        for key, value in snapshot_source.items()
        if (number := _number(value, nonnegative=False)) is not None
    }
    attempts = kinds["model"]
    invalid = model_outcomes["invalid_action"]
    partial = replay.result.status not in ("completed", "budget_exhausted")
    return {
        "schema_version": SCHEMA_VERSION,
        "episode_id": replay.config.episode_id,
        "source": {
            "canonical_replay_sha256": hashlib.sha256(
                json.dumps(
                    replay.model_dump(mode="json"),
                    sort_keys=True,
                    separators=(",", ":"),
                    allow_nan=False,
                ).encode()
            ).hexdigest(),
            "verification": "projection of recorded evidence; not an independent re-simulation",
        },
        "condition": _condition(replay),
        "definitions": DEFINITIONS,
        "result": {
            "status": replay.result.status,
            "finished_lap": replay.result.status == "completed"
            and replay.result.metrics.get("finished") == 1,
            "official_metrics": {} if partial else replay.result.metrics,
            "metrics_scope": "partial" if partial else "official",
            "snapshot_metrics": snapshot,
            "snapshot_scope": "partial" if partial else "final",
            "simulation_ticks": before.tick,
            "simulation_seconds": before.tick / replay.config.tick_rate,
        },
        "summary": {
            "decision_count": len(replay.frames),
            "invalid_timing_records": invalid_timing_records,
            "applied_actions": outcomes["applied"],
            "model_attempts": attempts,
            "inferred_model_attempts": inferred_calls,
            "non_model_decisions": kinds["non_model"],
            "unclassified_decisions": kinds["unclassified"],
            "outcome_counts": dict(outcomes),
            "model_outcome_counts": dict(model_outcomes),
            "failure_stage_counts": dict(failures),
            "invalid_action_rate": {
                "numerator": invalid,
                "denominator": attempts,
                "value": invalid / attempts if attempts else None,
            },
        },
        "timing": {
            "inference": _stats(inference, proxy_count),
            "capture": _stats(capture),
            "identity": _stats(identity),
            "recorded_decision_seconds": sum(
                frame.latency_seconds for frame in replay.frames
            ),
            "episode_wall_seconds": None,
            "worker_execution_seconds": None,
            "queue_seconds": None,
            "loading_seconds": None,
        },
        "tokens": {
            **{
                name: {
                    "reported_total": sum(values) if values else None,
                    "sample_count": len(values),
                    "model_attempts": attempts,
                }
                for name, values in tokens.items()
            },
            "cost_usd": None,
        },
        "speed": {
            "sample_count": len(speeds),
            "mean_sampled_mps": statistics.mean(speeds) if speeds else None,
            "max_sampled_mps": max(speeds) if speeds else None,
            "sampling": "applied action endpoints outside countdown",
        },
        "execution": {
            "status": "unavailable",
            "warning": "Execution timing was not recorded.",
        },
        "provenance": {
            "environment": replay.environment_provenance,
            "policy": replay.policy_provenance,
        },
        "decisions": decisions,
    }


def decisions_csv(analysis: dict[str, Any]) -> str:
    """Portable decision table; blanks represent unavailable measurements."""
    fields = [
        "schema_version",
        "episode_id",
        "condition_fingerprint",
        "canonical_replay_sha256",
        "execution_status",
        "execution_sha256",
        "worker_execution_seconds",
        "queue_seconds",
        "index",
        "input_tick",
        "output_tick",
        "ticks_advanced",
        "simulation_seconds",
        "race_seconds",
        "outcome",
        "decision_kind",
        "kind_source",
        "failure_stage",
        "decision_seconds",
        "inference_seconds",
        "inference_source",
        "capture_seconds",
        "identity_seconds",
        "sampled_speed_mps",
        "progress",
        "lateral_offset_m",
        "heading_error_rad",
        "prompt_tokens",
        "completion_tokens",
        "frame_sha256",
        "request_sha256",
        "action_json",
    ]
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for decision in analysis["decisions"]:
        row = {key: decision.get(key) for key in fields}
        row.update(
            schema_version=SCHEMA_VERSION,
            episode_id=analysis["episode_id"],
            condition_fingerprint=analysis["condition"]["fingerprint"],
            canonical_replay_sha256=analysis["source"]["canonical_replay_sha256"],
            execution_status=analysis["execution"]["status"],
            execution_sha256=analysis["source"].get("execution_sha256"),
            worker_execution_seconds=analysis["timing"].get("worker_execution_seconds"),
            queue_seconds=analysis["timing"].get("queue_seconds"),
            action_json=json.dumps(
                decision["action"], sort_keys=True, separators=(",", ":")
            )
            if decision["action"] is not None
            else None,
        )
        # CSV text is untrusted provider metadata; neutralize spreadsheet formulas.
        writer.writerow(
            {
                key: "'" + value
                if isinstance(value, str)
                and value.startswith(("=", "+", "-", "@", "\t", "\r"))
                else value
                for key, value in row.items()
            }
        )
    return output.getvalue()
