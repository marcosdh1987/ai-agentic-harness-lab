"""Vision failures preserve evidence and keep capture time out of inference."""

import pytest

from harness_lab_app.gameplay.contracts import DecisionFailure, EpisodeConfig
from harness_lab_app.gameplay.fixture import LineWorld
from harness_lab_app.gameplay.runner import run_episode


@pytest.mark.parametrize("stage", ["capture", "inference"])
def test_failed_vision_decision_keeps_evidence_without_advancing(tmp_path, stage):
    evidence = {
        "observation_mode": "vision",
        "failure_stage": stage,
        "model_call": stage == "inference",
        "frame_path": "frames/frozen.png",
        "frame_sha256": "test-frame",
        "capture_seconds": 0.2,
        "inference_seconds": 1.0 if stage == "inference" else 0.0,
    }

    def fail(_observation, _timeout):
        raise DecisionFailure(
            "Vision decision failed", outcome="timeout", provenance=evidence
        )

    clock = iter([0.0, 1.2])
    replay = run_episode(
        LineWorld(),
        fail,
        EpisodeConfig(
            episode_id="vision-failure", seed=7, decision_timeout_seconds=2.0
        ),
        tmp_path / "episode",
        clock=lambda: next(clock),
    )
    assert replay.result.status == "timeout"
    assert replay.result.simulation_ticks == 0
    assert replay.frames[0].provenance == evidence
    assert replay.result.inference_seconds == (1.0 if stage == "inference" else 0.0)
    assert replay.result.capture_seconds == pytest.approx(0.2)
