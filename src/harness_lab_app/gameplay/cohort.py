"""Descriptive matched-condition summaries of selected finalized recordings."""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from copy import deepcopy
from typing import Any

SCHEMA_VERSION = "racing-cohort.v1"
INFERENCE_SOURCES = ("recorded_provider_phase", "decision_duration_proxy")
UNCERTAINTY = {
    "available": False,
    "reason": "Selected convenience recordings are not known independent randomized trials; automatic confidence intervals are unavailable.",
}


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        return float(value) if math.isfinite(value) and value >= 0 else None
    except OverflowError:
        return None


def _stats(values: list[float]) -> dict[str, Any]:
    ordered = sorted(values)
    midpoint = len(ordered) // 2
    median = None
    if ordered:
        low, high = ordered[(len(ordered) - 1) // 2], ordered[midpoint]
        median = low + (high - low) / 2
    return {
        "sample_count": len(values),
        "total_seconds": _number(sum(values)) if values else None,
        "p50_seconds": median,
        "p95_seconds": ordered[math.ceil(len(values) * 0.95) - 1] if values else None,
    }


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(
            value, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def _treatment(policy: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    controller = str(policy.get("controller") or "").lower()
    if (
        policy.get("model_call") is False
        or controller.startswith("human")
        or "scripted" in controller
        or "calibration" in controller
    ):
        return {}, "non_model_controller"
    identity = (policy.get("provider"), policy.get("requested_model"))
    if not all(isinstance(value, str) and value.strip() for value in identity):
        return {}, "unknown_model_identity"
    treatment = {
        key: deepcopy(policy.get(key))
        for key in (
            "provider",
            "requested_model",
            "served_config",
            "model_facts",
            "controller",
        )
    }
    try:
        _digest(treatment)
    except (TypeError, ValueError):
        return {}, "invalid_treatment_provenance"
    return treatment, None


def _add_counts(counter: Counter[str], raw: Any) -> None:
    for key, value in _mapping(raw).items():
        if isinstance(key, str) and type(value) is int and value >= 0:
            counter[key] += value


def _summarize_group(
    condition: dict[str, Any], treatment: dict[str, Any], episodes: list[dict[str, Any]]
) -> dict[str, Any]:
    statuses: Counter[str] = Counter()
    stages: Counter[str] = Counter()
    outcomes: Counter[str] = Counter()
    model_outcomes: Counter[str] = Counter()
    inference: dict[str, list[float]] = {source: [] for source in INFERENCE_SOURCES}
    finished = attempts = 0
    finish_times: list[float] = []
    for episode in episodes:
        result = _mapping(episode.get("result"))
        summary = _mapping(episode.get("summary"))
        status = result.get("status")
        statuses[status if isinstance(status, str) and status else "unreported"] += 1
        is_finished = result.get("finished_lap") is True
        finished += is_finished
        finish = _number(
            _mapping(result.get("official_metrics")).get("finish_time_seconds")
        )
        if is_finished and finish is not None:
            finish_times.append(finish)
        raw_attempts = summary.get("model_attempts")
        if type(raw_attempts) is int and raw_attempts >= 0:
            attempts += raw_attempts
        _add_counts(stages, summary.get("failure_stage_counts"))
        _add_counts(outcomes, summary.get("outcome_counts"))
        _add_counts(model_outcomes, summary.get("model_outcome_counts"))
        decisions = episode.get("decisions")
        for decision in decisions if isinstance(decisions, list) else []:
            row = _mapping(decision)
            source = row.get("inference_source")
            value = _number(row.get("inference_seconds"))
            if (
                row.get("decision_kind") == "model"
                and isinstance(source, str)
                and source in inference
                and value is not None
            ):
                inference[source].append(value)
    invalid = model_outcomes["invalid_action"]
    treatment_fingerprint = _digest(treatment)
    return {
        "group_key": _digest([condition["fingerprint"], treatment_fingerprint]),
        "condition_fingerprint": condition["fingerprint"],
        "condition": deepcopy(condition),
        "treatment_fingerprint": treatment_fingerprint,
        "treatment": treatment,
        "episode_ids": [item["episode_id"] for item in episodes],
        "episode_count": len(episodes),
        "completion_rate": {
            "numerator": finished,
            "denominator": len(episodes),
            "value": finished / len(episodes),
        },
        "finish_time_seconds": {
            **_stats(finish_times),
            "finished_episode_count": finished,
            "coverage": len(finish_times) / finished if finished else None,
        },
        "status_counts": dict(statuses),
        "failure_stage_counts": dict(stages),
        "outcome_counts": dict(outcomes),
        "model_outcome_counts": dict(model_outcomes),
        "model_attempts": attempts,
        "invalid_action_rate": {
            "numerator": invalid,
            "denominator": attempts,
            "value": invalid / attempts if attempts else None,
        },
        "inference": {source: _stats(values) for source, values in inference.items()},
    }


def summarize_cohort(analyses: list[dict]) -> dict:
    """Group unique recorded episodes; never infer winners or independent trials."""
    seen: set[str] = set()
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    provenance: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    excluded: list[dict[str, Any]] = []
    for analysis in analyses:
        episode_id = analysis.get("episode_id")
        if not isinstance(episode_id, str) or not episode_id:
            raise ValueError("Each analysis must have a nonempty episode_id")
        if episode_id in seen:
            raise ValueError(f"Duplicate episode: {episode_id}")
        seen.add(episode_id)
        condition = _mapping(analysis.get("condition"))
        fingerprint = condition.get("fingerprint")
        treatment, code = _treatment(
            _mapping(_mapping(analysis.get("provenance")).get("policy"))
        )
        missing: list[str] = []
        if code is None:
            missing = [
                field
                for field in ("served_config", "model_facts")
                if not isinstance(treatment.get(field), dict) or not treatment[field]
            ]
            if missing:
                code = "missing_model_configuration"
        if not isinstance(fingerprint, str) or not fingerprint:
            code = "missing_condition_fingerprint"
            raw_missing = condition.get("missing_fields")
            missing = (
                [field for field in raw_missing if isinstance(field, str)]
                if isinstance(raw_missing, list)
                else []
            )
        if code:
            excluded.append(
                {"episode_id": episode_id, "code": code, "missing_fields": missing}
            )
            continue
        key = (str(fingerprint), _digest(treatment))
        groups.setdefault(key, []).append(analysis)
        provenance[key] = condition, treatment
    included = len(analyses) - len(excluded)
    return {
        "schema_version": SCHEMA_VERSION,
        "selection": {
            "episode_count": len(analyses),
            "included_episode_count": included,
            "excluded_episode_count": len(excluded),
        },
        "denominator_scope": "Selected finalized recording convenience sample only; excludes launches or preflight failures without recordings. Every included recorded episode counts, including provider/capture errors, cancellations and budget stops.",
        "groups": [
            _summarize_group(*provenance[key], episodes)
            for key, episodes in sorted(groups.items())
        ],
        "excluded": excluded,
        "uncertainty": deepcopy(UNCERTAINTY),
        "limitations": [
            "Matched conditions and model configuration do not establish a randomized controlled experiment.",
            "A single fixed track does not establish general model ability.",
            "Finish-time statistics are conditional on finishing with a reported official time; missing times are not zero.",
            "Inference percentiles pool recorded decision samples separately by measured phase and legacy proxy; samples are not independent trials.",
        ],
    }
