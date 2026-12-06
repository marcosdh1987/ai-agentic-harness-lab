"""Analytic cohort ledgers with failures and deliberately incomplete evidence."""

import json
from copy import deepcopy

import pytest

from harness_lab_app.gameplay.cohort import summarize_cohort


def episode(episode_id="a", *, finished=True, status="completed", condition="text-30"):
    return {
        "episode_id": episode_id,
        "condition": {"fingerprint": condition, "missing_fields": []},
        "provenance": {
            "policy": {
                "provider": "lmstudio-direct",
                "requested_model": "fixture-model",
                "served_config": {"context_length": 4096},
                "model_facts": {"quantization": "Q4"},
                "instance_id": "first-load",
            }
        },
        "result": {
            "status": status,
            "finished_lap": finished,
            "official_metrics": {"finish_time_seconds": 20 if finished else None},
        },
        "summary": {
            "model_attempts": 1,
            "model_outcome_counts": {"applied": 1},
            "outcome_counts": {"applied": 1},
            "failure_stage_counts": {},
        },
        "decisions": [
            {
                "decision_kind": "model",
                "inference_source": "recorded_provider_phase",
                "inference_seconds": 2,
            }
        ],
    }


def test_failures_without_provider_attempts_remain_in_completion_denominator():
    episodes = [episode()]
    failures = {
        "provider_error": "inference",
        "capture_error": "capture",
        "wall_budget_exhausted": "wall_budget",
        "cancelled": "cancellation",
        "invalid_action": "action_validation",
    }
    for status, stage in failures.items():
        item = episode(status, finished=False, status=status)
        item["summary"] = {
            "model_attempts": 0,
            "failure_stage_counts": {stage: 1},
            "outcome_counts": {status: 1},
        }
        item["decisions"] = []
        episodes.append(item)
    result = summarize_cohort(episodes)
    group = result["groups"][0]
    assert group["completion_rate"] == {
        "numerator": 1,
        "denominator": 6,
        "value": 1 / 6,
    }
    assert group["episode_ids"] == [item["episode_id"] for item in episodes]
    assert group["status_counts"] == {"completed": 1, **dict.fromkeys(failures, 1)}
    assert group["failure_stage_counts"] == dict.fromkeys(failures.values(), 1)
    assert group["finish_time_seconds"]["sample_count"] == 1
    assert result["schema_version"] == "racing-cohort.v1"


def test_condition_and_model_configuration_each_define_separate_groups():
    items = [
        episode("text"),
        episode("vision", condition="vision-30"),
        episode("cadence", condition="text-60"),
        episode("config"),
    ]
    items[-1]["provenance"]["policy"]["served_config"]["context_length"] = 8192
    result = summarize_cohort(items)
    assert len(result["groups"]) == 4
    assert len({group["group_key"] for group in result["groups"]}) == 4


def test_instance_reload_does_not_split_replicates_and_preserves_provenance():
    one, two = episode(), episode("reload")
    two["provenance"]["policy"]["instance_id"] = "new-load"
    original = deepcopy([one, two])
    result = summarize_cohort([one, two])
    assert len(result["groups"]) == 1
    assert result["groups"][0]["treatment"]["served_config"] == {"context_length": 4096}
    assert "instance_id" not in result["groups"][0]["treatment"]
    assert [one, two] == original
    assert (
        summarize_cohort([two, one])["groups"][0]["group_key"]
        == result["groups"][0]["group_key"]
    )


@pytest.mark.parametrize(
    "policy,code",
    [
        ({}, "unknown_model_identity"),
        ({"controller": "mystery"}, "unknown_model_identity"),
        ({"controller": "human-recorded-controls"}, "non_model_controller"),
        ({"controller": "scripted-calibration"}, "non_model_controller"),
    ],
)
def test_non_models_and_unknown_identity_are_explicitly_excluded(policy, code):
    item = episode()
    item["provenance"]["policy"] = policy
    result = summarize_cohort([item])
    assert not result["groups"]
    assert result["excluded"] == [
        {"episode_id": "a", "code": code, "missing_fields": []}
    ]


def test_missing_condition_lists_missing_fields_without_guessing():
    item = episode()
    item["condition"] = {
        "fingerprint": None,
        "missing_fields": ["engine_sha256", "wall_budget_seconds"],
    }
    result = summarize_cohort([item])
    assert result["excluded"] == [
        {
            "episode_id": "a",
            "code": "missing_condition_fingerprint",
            "missing_fields": ["engine_sha256", "wall_budget_seconds"],
        }
    ]


def test_finish_stats_are_conditional_and_missing_coverage_is_visible():
    items = [episode(str(i)) for i in range(3)]
    items[0]["result"]["official_metrics"]["finish_time_seconds"] = 10
    items[1]["result"]["official_metrics"]["finish_time_seconds"] = 30
    items[2]["result"]["official_metrics"]["finish_time_seconds"] = None
    stats = summarize_cohort(items)["groups"][0]["finish_time_seconds"]
    assert stats == {
        "sample_count": 2,
        "finished_episode_count": 3,
        "coverage": 2 / 3,
        "total_seconds": 40,
        "p50_seconds": 20,
        "p95_seconds": 30,
    }


def test_measured_and_proxy_latencies_have_separate_pooled_decision_percentiles():
    one, two = episode(), episode("legacy")
    one["decisions"] *= 2
    two["decisions"] = [
        {
            "decision_kind": "model",
            "inference_source": "decision_duration_proxy",
            "inference_seconds": 100,
        }
    ]
    inference = summarize_cohort([one, two])["groups"][0]["inference"]
    assert inference["recorded_provider_phase"] == {
        "sample_count": 2,
        "total_seconds": 4,
        "p50_seconds": 2,
        "p95_seconds": 2,
    }
    assert inference["decision_duration_proxy"] == {
        "sample_count": 1,
        "total_seconds": 100,
        "p50_seconds": 100,
        "p95_seconds": 100,
    }


def test_nonfinite_boolean_negative_and_non_model_measurements_are_not_samples():
    item = episode()
    item["result"]["official_metrics"]["finish_time_seconds"] = float("nan")
    item["decisions"] = [
        {"decision_kind": kind, "inference_source": source, "inference_seconds": value}
        for kind, source, value in [
            ("model", "recorded_provider_phase", float("inf")),
            ("model", "recorded_provider_phase", True),
            ("model", "recorded_provider_phase", -1),
            ("non_model", "recorded_provider_phase", 10),
            ("model", "unknown", 10),
        ]
    ]
    result = summarize_cohort([item])
    group = result["groups"][0]
    assert group["finish_time_seconds"]["sample_count"] == 0
    assert group["finish_time_seconds"]["p50_seconds"] is None
    assert group["inference"]["recorded_provider_phase"]["total_seconds"] is None
    json.dumps(result, allow_nan=False)


def test_duplicate_episode_ids_are_rejected_even_when_excluded():
    item = episode()
    with pytest.raises(ValueError, match="Duplicate episode"):
        summarize_cohort([item, deepcopy(item)])


def test_empty_selection_and_uncertainty_do_not_invent_rankings_or_intervals():
    assert summarize_cohort([])["groups"] == []
    result = summarize_cohort([episode()])
    assert result["uncertainty"]["available"] is False
    assert "independent" in result["uncertainty"]["reason"]
    assert "fixed" in " ".join(result["limitations"])
    assert not {"winner", "ranking", "confidence_interval"}.intersection(result)


def test_nearest_rank_p95_uses_pooled_samples_and_ignores_nonfinish_times():
    item = episode(finished=False)
    item["result"]["official_metrics"]["finish_time_seconds"] = 3
    item["decisions"] = [
        {
            "decision_kind": "model",
            "inference_source": "recorded_provider_phase",
            "inference_seconds": value,
        }
        for value in range(1, 22)
    ]
    group = summarize_cohort([item])["groups"][0]
    assert group["inference"]["recorded_provider_phase"]["p95_seconds"] == 20
    assert group["finish_time_seconds"]["sample_count"] == 0
    assert group["finish_time_seconds"]["coverage"] is None


def test_large_finite_metrics_cannot_create_nonfinite_json_aggregates():
    items = [episode("large-a"), episode("large-b")]
    for item in items:
        item["result"]["official_metrics"]["finish_time_seconds"] = 1e308
        item["decisions"][0]["inference_seconds"] = 1e308
    result = summarize_cohort(items)
    assert result["groups"][0]["finish_time_seconds"]["p50_seconds"] == 1e308
    assert result["groups"][0]["finish_time_seconds"]["total_seconds"] is None
    json.dumps(result, allow_nan=False)


def test_malformed_counts_do_not_become_recorded_zeroes_or_false_invalid_actions():
    item = episode()
    item["summary"] = {
        "model_attempts": True,
        "model_outcome_counts": {"invalid_action": float("nan")},
        "failure_stage_counts": {"capture": -1},
        "outcome_counts": {"applied": "1"},
    }
    group = summarize_cohort([item])["groups"][0]
    assert group["invalid_action_rate"]["value"] is None
    assert group["failure_stage_counts"] == {}
    assert group["outcome_counts"] == {}


def test_model_facts_and_controller_identity_split_treatments():
    items = [episode("base"), episode("quant"), episode("controller")]
    items[1]["provenance"]["policy"]["model_facts"]["quantization"] = "Q8"
    items[2]["provenance"]["policy"]["controller"] = "agent-controller.v2"
    assert len(summarize_cohort(items)["groups"]) == 3


@pytest.mark.parametrize("field", ["served_config", "model_facts"])
@pytest.mark.parametrize("value", [None, {}, [], "unreported"])
def test_missing_model_configuration_is_excluded_instead_of_pooled(field, value):
    known, unknown = episode("known"), episode("unknown")
    unknown["provenance"]["policy"][field] = value
    result = summarize_cohort([known, unknown])
    assert result["selection"]["included_episode_count"] == 1
    assert result["groups"][0]["episode_ids"] == ["known"]
    assert result["excluded"] == [
        {
            "episode_id": "unknown",
            "code": "missing_model_configuration",
            "missing_fields": [field],
        }
    ]


def test_missing_model_configuration_lists_every_unreported_field():
    item = episode()
    del item["provenance"]["policy"]["served_config"]
    del item["provenance"]["policy"]["model_facts"]
    result = summarize_cohort([item])
    assert result["groups"] == []
    assert result["excluded"][0]["missing_fields"] == ["served_config", "model_facts"]
