"""Vision launch uses an explicit profile and never queues failed preflight."""

from types import SimpleNamespace

import pytest

from harness_lab_app.gameplay import racing_service as module


def test_vision_launch_freezes_mode_instance_and_budget(session, tmp_path, monkeypatch):
    base = SimpleNamespace(provenance={"instance_id": "loaded-only"})
    monkeypatch.setattr(module.LMStudioPolicy, "connect", lambda *_args: base)
    queued = []
    monkeypatch.setattr(module, "enqueue_race", queued.append)
    checked = []

    def vision(policy, directory):
        assert policy is base
        checked.append(directory)
        return SimpleNamespace(provenance={**base.provenance, "camera": "follow"})

    monkeypatch.setattr(module, "vision_policy", vision, raising=False)
    service = module.RacingService(session, tmp_path)
    row = service.launch_model(7, "local-model", observation_mode="vision")
    assert row.policy_json["observation_mode"] == "vision"
    assert row.policy_json["instance_id"] == "loaded-only"
    assert checked == [tmp_path / row.episode_id / "gameplay"]
    assert queued == [row.episode_id]
    assert service._config(row).decision_timeout_seconds == 60.0


def test_failed_vision_preflight_does_not_persist_or_queue(
    session, tmp_path, monkeypatch
):
    monkeypatch.setattr(module.LMStudioPolicy, "connect", lambda *_args: object())

    def unavailable(*_args):
        raise ValueError("Vision capture is unavailable")

    monkeypatch.setattr(module, "vision_policy", unavailable, raising=False)
    monkeypatch.setattr(module, "enqueue_race", lambda *_args: pytest.fail("queued"))
    service = module.RacingService(session, tmp_path)
    with pytest.raises(ValueError, match="capture"):
        service.launch_model(7, "local-model", observation_mode="vision")
    assert service.list_episodes() == []


def test_renderer_change_after_queue_stops_before_inference(
    session, tmp_path, monkeypatch
):
    from harness_lab_app.models import GameplayEpisode

    row = GameplayEpisode(
        episode_id="race-" + "c" * 20,
        seed=7,
        controller="model",
        model="local-model",
        policy_json={
            "instance_id": "same",
            "observation_mode": "vision",
            "renderer_sha256": "old",
        },
    )
    session.add(row)
    session.commit()
    base = SimpleNamespace(instance_id="same", provenance={})
    monkeypatch.setattr(module.LMStudioPolicy, "connect", lambda *_args: base)
    monkeypatch.setattr(
        module,
        "vision_policy",
        lambda *_args: SimpleNamespace(provenance={"renderer_sha256": "new"}),
    )
    monkeypatch.setattr(
        module, "run_episode", lambda *_args, **_kwargs: pytest.fail("inference began")
    )
    service = module.RacingService(session, tmp_path)
    service.execute(row.episode_id)
    assert service.get(row.episode_id).state == "failed"
