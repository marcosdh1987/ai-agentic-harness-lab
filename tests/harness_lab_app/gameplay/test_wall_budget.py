"""Wall limits terminate explicitly and preserve verified simulation progress."""

import json
from typing import ClassVar

import pytest

from harness_lab_app.gameplay.contracts import (
    EpisodeCancelled,
    EpisodeConfig,
    PolicyReply,
)
from harness_lab_app.gameplay.fixture import LineWorld
from harness_lab_app.gameplay.racing_service import RacingService
from harness_lab_app.gameplay.replay import verify_replay
from harness_lab_app.gameplay.runner import run_episode


def right(observation, timeout):
    return PolicyReply(
        action_json=json.dumps(
            {"observation_id": observation.observation_id, "controls": {"move": 1.0}}
        )
    )


def test_wall_stop_preserves_partial_progress_and_is_not_a_model_call(tmp_path):
    clock = iter([0.0, 1.0, 5.0])
    calls = []

    def policy(observation, timeout):
        calls.append(timeout)
        return right(observation, timeout)

    replay = run_episode(
        LineWorld(),
        policy,
        EpisodeConfig(episode_id="wall", seed=7),
        tmp_path / "episode",
        clock=lambda: next(clock),
        wall_deadline=5.0,
    )
    assert replay.result.status == "wall_budget_exhausted"
    assert replay.result.metrics_scope == "partial"
    assert replay.result.metrics == {"reached_goal": 0.0, "distance_remaining": 2.0}
    assert replay.result.simulation_ticks == 2
    assert calls == [5.0]
    assert replay.frames[-1].provenance["model_call"] is False
    assert replay.result.inference_seconds == 1.0
    assert verify_replay(tmp_path / "episode" / "replay.json", LineWorld()) == replay


@pytest.mark.parametrize("reply_kind", ["action", "timeout", "provider_error"])
def test_wall_boundary_discards_late_actions_and_distinguishes_timeout(
    tmp_path, reply_kind
):
    clock = iter([4.0, 5.0])
    supplied = []

    def policy(observation, timeout):
        supplied.append(timeout)
        if reply_kind == "timeout":
            raise TimeoutError
        if reply_kind == "provider_error":
            raise ConnectionError
        return right(observation, timeout)

    replay = run_episode(
        LineWorld(),
        policy,
        EpisodeConfig(episode_id="wall", seed=7),
        tmp_path / "episode",
        clock=lambda: next(clock),
        wall_deadline=5.0,
    )
    assert supplied == [1.0]
    assert replay.result.status == "wall_budget_exhausted"
    assert replay.result.simulation_ticks == 0
    assert replay.frames[0].action is None
    assert replay.frames[0].provenance.get("model_call") is not False
    assert verify_replay(tmp_path / "episode" / "replay.json", LineWorld()) == replay


@pytest.mark.parametrize("during_call", [False, True])
def test_cancellation_has_precedence_over_wall_budget(tmp_path, during_call):
    clock = iter([0.0, 5.0] if during_call else [5.0])
    cancelled = not during_call

    def policy(observation, timeout):
        nonlocal cancelled
        cancelled = True
        return right(observation, timeout)

    replay = run_episode(
        LineWorld(),
        policy,
        EpisodeConfig(episode_id="wall", seed=7),
        tmp_path / "episode",
        clock=lambda: next(clock),
        wall_deadline=5.0,
        cancellation_requested=lambda: cancelled,
    )
    assert replay.result.status == "cancelled"
    assert replay.result.simulation_ticks == 0


def test_policy_cancellation_is_not_overwritten_by_elapsed_deadline(tmp_path):
    def policy(observation, timeout):
        raise EpisodeCancelled

    clock = iter([0.0, 5.0])
    replay = run_episode(
        LineWorld(),
        policy,
        EpisodeConfig(episode_id="wall", seed=7),
        tmp_path / "episode",
        clock=lambda: next(clock),
        wall_deadline=5.0,
    )
    assert replay.result.status == "cancelled"


def test_decision_timeout_before_wall_limit_remains_inconclusive(tmp_path):
    clock = iter([0.0, 2.0])
    replay = run_episode(
        LineWorld(),
        right,
        EpisodeConfig(episode_id="wall", seed=7, decision_timeout_seconds=1.0),
        tmp_path / "episode",
        clock=lambda: next(clock),
        wall_deadline=5.0,
    )
    assert replay.result.status == "timeout"
    assert replay.result.metrics == {}
    assert "metrics_scope" not in replay.result.model_dump(mode="json")


@pytest.mark.parametrize("expires_during_call", [False, True])
def test_service_wall_stop_is_failed_with_partial_metrics(
    session, tmp_path, monkeypatch, expires_during_call
):
    from types import SimpleNamespace

    import harness_lab_app.gameplay.racing_service as module

    now = 0.0
    calls = 0

    class Environment(LineWorld):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def step(self, controls, ticks):
            nonlocal now
            events = super().step(controls, ticks)
            now = 590.0 if expires_during_call else 600.0
            return events

    class Service(RacingService):
        environment_type = Environment
        tick_rate = 10
        action_ticks = 2
        max_ticks = 20
        countdown_policy = staticmethod(lambda policy: policy)

    class Policy:
        instance_id = "test"
        provenance: ClassVar = {"provider": "fake", "instance_id": "test"}

        def __call__(self, observation, timeout):
            nonlocal now, calls
            calls += 1
            if calls == 2:
                assert timeout == 10.0
                now = 600.0
                raise TimeoutError
            now = 1.0
            return right(observation, timeout)

    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(module.LMStudioPolicy, "connect", lambda *_args: Policy())
    service = Service(session, tmp_path)
    row = service._new(7, "model", "test")
    row.policy_json = {"instance_id": "test"}
    service._save(row)
    service.execute(row.episode_id)
    result = service.get(row.episode_id)
    assert result.state == "failed"
    assert result.failure_reason == "Episode stopped: wall_budget_exhausted"
    assert result.result_json["status"] == "wall_budget_exhausted"
    assert result.result_json["metrics_scope"] == "partial"
    assert result.result_json["metrics"]["distance_remaining"] == 2.0
    assert calls == (2 if expires_during_call else 1)
    assert verify_replay(
        tmp_path / row.episode_id / "gameplay" / "replay.json", LineWorld()
    )
