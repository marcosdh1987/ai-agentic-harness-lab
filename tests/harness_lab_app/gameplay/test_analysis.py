"""Independent ledger checks: honest denominators, phase clocks and missing data."""

import csv
import io

import pytest

from harness_lab_app.gameplay.analysis import analyze_replay, decisions_csv
from harness_lab_app.gameplay.contracts import Action, EpisodeConfig, PolicyReply
from harness_lab_app.gameplay.fixture import LineWorld
from harness_lab_app.gameplay.runner import run_episode


def recorded(tmp_path, *, provenance=None, replies=None):
    clock = iter([0.0, 1.0, 2.0, 5.0])
    replies = iter(replies or [{}, {}])

    def policy(observation, timeout):
        return PolicyReply(
            action_json=Action(
                observation_id=observation.observation_id, controls={"move": 1.0}
            ).model_dump_json(),
            provenance=next(replies),
        )

    return run_episode(
        LineWorld(),
        policy,
        EpisodeConfig(episode_id="analysis-test", seed=7),
        tmp_path / "episode",
        clock=lambda: next(clock),
        policy_provenance=provenance
        or {"provider": "lmstudio-direct", "requested_model": "fixture"},
    )


def test_latency_counts_and_legacy_proxy_are_explicit(tmp_path):
    data = analyze_replay(recorded(tmp_path))
    assert data["schema_version"] == "racing-analysis.v1"
    assert data["summary"]["model_attempts"] == 2
    assert data["summary"]["invalid_action_rate"] == {
        "numerator": 0,
        "denominator": 2,
        "value": 0.0,
    }
    assert data["timing"]["inference"]["sample_count"] == 2
    assert data["timing"]["inference"]["p50_seconds"] == 2.0
    assert data["timing"]["inference"]["p95_seconds"] == 3.0
    assert data["timing"]["inference"]["proxy_sample_count"] == 2
    assert data["timing"]["capture"]["total_seconds"] is None
    assert data["timing"]["episode_wall_seconds"] is None
    assert data["condition"]["fingerprint"] is None
    assert "engine_sha256" in data["condition"]["missing_fields"]


def test_countdown_and_human_calls_do_not_inflate_model_denominator(tmp_path):
    data = analyze_replay(
        recorded(
            tmp_path,
            provenance={"controller": "human-recorded-controls"},
            replies=[{"model_call": False}, {}],
        )
    )
    assert data["summary"]["model_attempts"] == 0
    assert data["summary"]["invalid_action_rate"]["value"] is None
    assert data["timing"]["inference"]["sample_count"] == 0
    assert data["summary"]["non_model_decisions"] == 2


def test_unreported_controller_is_not_assumed_to_be_a_model(tmp_path):
    replay = recorded(tmp_path).model_copy(update={"policy_provenance": {}})
    data = analyze_replay(replay)
    assert data["summary"]["unclassified_decisions"] == 2
    assert data["summary"]["model_attempts"] == 0


def test_separate_phase_times_and_partial_token_coverage(tmp_path):
    replies = [
        {
            "model_call": True,
            "capture_seconds": 0.2,
            "inference_seconds": 0.5,
            "identity_check_seconds": 0.1,
            "prompt_tokens": 12,
            "completion_tokens": 3,
        },
        {"model_call": True, "capture_seconds": 0.3, "inference_seconds": 2.0},
    ]
    data = analyze_replay(recorded(tmp_path, replies=replies))
    assert data["timing"]["capture"]["total_seconds"] == pytest.approx(0.5)
    assert data["timing"]["inference"]["total_seconds"] == pytest.approx(2.5)
    assert data["tokens"]["prompt"] == {
        "reported_total": 12,
        "sample_count": 1,
        "model_attempts": 2,
    }
    assert data["tokens"]["completion"]["reported_total"] == 3
    assert data["tokens"]["cost_usd"] is None


def test_invalid_phase_claim_does_not_become_measured_latency(tmp_path):
    data = analyze_replay(
        recorded(
            tmp_path,
            replies=[{"inference_seconds": 1000.0}, {"inference_seconds": True}],
        )
    )
    assert data["timing"]["inference"]["proxy_sample_count"] == 2
    assert data["timing"]["inference"]["total_seconds"] == 4.0


def test_failure_keeps_snapshot_separate_from_official_result(tmp_path):
    replay = recorded(tmp_path)
    last = replay.frames[-1]
    snapshot = {"finished": 0.0, "progress": 0.25, "collisions": 2.0}
    last.observation.state["metrics"] = snapshot
    last.outcome = "provider_error"
    last.provenance = {"model_call": True, "failure_stage": "inference"}
    replay.result.status = "provider_error"
    replay.result.metrics = {}
    data = analyze_replay(replay)
    assert data["result"]["official_metrics"] == {}
    assert data["result"]["snapshot_metrics"] == snapshot
    assert data["result"]["snapshot_scope"] == "partial"
    assert data["summary"]["failure_stage_counts"] == {"inference": 1}
    assert data["result"]["finished_lap"] is False


def test_decisions_use_input_and_output_ticks_without_fake_advancement(tmp_path):
    data = analyze_replay(recorded(tmp_path))
    assert [(d["input_tick"], d["output_tick"]) for d in data["decisions"]] == [
        (0, 2),
        (2, 4),
    ]
    assert data["decisions"][0]["action"] == {"move": 1.0}
    assert data["decisions"][0]["sampled_speed_mps"] is None
    assert data["speed"]["sample_count"] == 0
    assert data["speed"]["mean_sampled_mps"] is None


def test_condition_fingerprint_separates_modality_and_cadence(tmp_path):
    replay = recorded(tmp_path)
    replay.environment_provenance["engine_sha256"] = "a" * 64
    replay.policy_provenance.update(
        {"observation_mode": "text", "policy_version": "p1", "wall_budget_seconds": 600}
    )
    one = analyze_replay(replay)["condition"]["fingerprint"]
    assert one
    replay.policy_provenance["observation_mode"] = "vision"
    replay.policy_provenance.update(
        {
            "frame_contract": {"width": 640},
            "renderer_sha256": "b" * 64,
            "browser_version": "fixture",
            "graphics_backend": "software",
        }
    )
    two = analyze_replay(replay)["condition"]["fingerprint"]
    assert two and two != one
    replay.config.ticks_per_action = 1
    assert analyze_replay(replay)["condition"]["fingerprint"] != two


def test_csv_has_version_units_and_blank_missing_values(tmp_path):
    data = analyze_replay(recorded(tmp_path))
    rows = list(csv.DictReader(io.StringIO(decisions_csv(data))))
    assert len(rows) == 2
    assert rows[0]["schema_version"] == "racing-analysis.v1"
    assert (
        rows[0]["canonical_replay_sha256"] == data["source"]["canonical_replay_sha256"]
    )
    assert rows[0]["sampled_speed_mps"] == ""
    assert rows[0]["input_tick"] == "0"
    assert rows[1]["decision_seconds"] == "3.0"


def test_partial_wall_stop_has_snapshot_without_official_metrics(tmp_path):
    replay = recorded(tmp_path)
    replay.result.status = "wall_budget_exhausted"
    replay.result.metrics_scope = "partial"
    replay.frames[-1].outcome = "wall_budget_exhausted"
    replay.frames[-1].provenance = {"model_call": False}
    data = analyze_replay(replay)
    assert data["result"]["official_metrics"] == {}
    assert data["result"]["snapshot_scope"] == "partial"
    assert data["summary"]["model_attempts"] == 1
    assert data["result"]["finished_lap"] is False


def test_speed_is_an_endpoint_sample_and_excludes_countdown(tmp_path):
    replay = recorded(tmp_path)
    replay.initial.state["phase"] = "countdown"
    for frame, speed in zip(replay.frames, [0.0, 20.0], strict=True):
        frame.observation.state.update(phase="racing", speed=speed)
    data = analyze_replay(replay)
    assert data["speed"]["sample_count"] == 1
    assert data["speed"]["mean_sampled_mps"] == 20.0
    replay.initial.state["phase"] = "racing"
    data = analyze_replay(replay)
    assert data["speed"]["mean_sampled_mps"] == 10.0
    assert data["speed"]["max_sampled_mps"] == 20.0


def test_canonical_source_digest_changes_with_recorded_evidence(tmp_path):
    replay = recorded(tmp_path)
    one = analyze_replay(replay)["source"]["canonical_replay_sha256"]
    assert len(one) == 64
    replay.frames[0].response_text = "different preserved response"
    assert analyze_replay(replay)["source"]["canonical_replay_sha256"] != one


def test_impossible_phase_totals_are_not_reported_as_measurements(tmp_path):
    replay = recorded(
        tmp_path,
        replies=[
            {"model_call": True, "inference_seconds": 0.8, "capture_seconds": 0.8},
            {},
        ],
    )
    data = analyze_replay(replay)
    assert data["decisions"][0]["inference_source"] == "decision_duration_proxy"
    assert data["decisions"][0]["capture_seconds"] is None
    assert data["summary"]["invalid_timing_records"] == 1


def test_csv_neutralizes_formula_metadata_and_retains_unknown_tokens(tmp_path):
    replay = recorded(tmp_path)
    replay.frames[-1].outcome = "provider_error"
    replay.frames[-1].provenance = {
        "model_call": True,
        "failure_stage": "=1+1",
        "prompt_tokens": True,
        "completion_tokens": -3,
    }
    data = analyze_replay(replay)
    rows = list(csv.DictReader(io.StringIO(decisions_csv(data))))
    assert rows[-1]["failure_stage"] == "'=1+1"
    assert data["tokens"]["prompt"]["reported_total"] is None
    assert data["tokens"]["completion"]["reported_total"] is None


def test_text_timeout_at_wall_boundary_still_counts_provider_attempt(tmp_path):
    from harness_lab_app.gameplay.runner import run_episode

    clock = iter([0.0, 1.0])
    called = []

    def timeout(observation, seconds):
        called.append(seconds)
        raise TimeoutError()

    replay = run_episode(
        LineWorld(),
        timeout,
        EpisodeConfig(episode_id="wall-analysis", seed=7),
        tmp_path / "wall",
        clock=lambda: next(clock),
        wall_deadline=1.0,
        policy_provenance={"provider": "lmstudio-direct"},
    )
    assert called == [1.0]
    assert replay.result.status == "wall_budget_exhausted"
    assert analyze_replay(replay)["summary"]["model_attempts"] == 1


def test_identity_failure_does_not_invent_a_zero_capture_sample(tmp_path):
    replay = recorded(tmp_path)
    replay.frames[0].outcome = "provider_error"
    replay.frames[0].provenance = {
        "model_call": False,
        "failure_stage": "model_identity",
        "inference_seconds": 0.0,
        "capture_seconds": 0.0,
        "identity_check_seconds": 0.1,
    }
    replay.frames = replay.frames[:1]
    replay.result.status = "provider_error"
    data = analyze_replay(replay)
    assert data["timing"]["capture"]["sample_count"] == 0
    assert data["timing"]["capture"]["total_seconds"] is None
    assert data["decisions"][0]["capture_seconds"] is None


@pytest.mark.parametrize("mode", ["text", "vision"])
def test_episode_totals_use_separately_recorded_provider_phase(tmp_path, mode):
    replay = recorded(
        tmp_path,
        replies=[
            {"model_call": True, "observation_mode": mode, "inference_seconds": 0.5},
            {"model_call": True, "observation_mode": mode, "inference_seconds": 2.0},
        ],
    )
    assert replay.result.inference_seconds == 2.5
    assert replay.result.latency_p50_seconds == 1.25
