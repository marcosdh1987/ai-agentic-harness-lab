"""Responsive uploads retain the physical world and verify their own cadence."""

import json
import shutil

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from harness_lab_app.db import get_session
from harness_lab_app.gameplay.api import HumanRace, racing_router
from harness_lab_app.gameplay.racing import RacingEnvironment
from harness_lab_app.gameplay.racing_service import RacingService
from harness_lab_app.gameplay.replay import verify_replay

CONTROL = {"throttle": 1.0, "brake": 0.0, "steer": 0.0, "reset": 0.0}
NODE = pytest.mark.skipif(not shutil.which("node"), reason="Node required")


def test_profile_bounds_and_legacy_default():
    assert HumanRace(actions=[CONTROL]).input_profile == "standard"
    assert (
        len(HumanRace(input_profile="responsive", actions=[CONTROL] * 7200).actions)
        == 7200
    )
    for profile, count in [("standard", 601), ("responsive", 7201), ("responsive", 0)]:
        with pytest.raises(ValidationError):
            HumanRace(input_profile=profile, actions=[CONTROL] * count)


@pytest.mark.parametrize("profile,count", [("standard", 601), ("responsive", 7201)])
def test_oversized_http_body_rejected_before_service(monkeypatch, profile, count):
    app = FastAPI()
    app.include_router(racing_router)
    app.dependency_overrides[get_session] = lambda: None

    def forbidden(*args, **kwargs):
        pytest.fail("Invalid upload reached persistence")

    monkeypatch.setattr(RacingService, "save_human", forbidden)
    response = TestClient(app).post(
        "/api/gameplay/racing/human",
        json={"input_profile": profile, "actions": [CONTROL] * count},
    )
    assert response.status_code == 422


def test_http_passes_profile_and_preserves_old_client_default(monkeypatch):
    app = FastAPI()
    app.include_router(racing_router)
    app.dependency_overrides[get_session] = lambda: None
    profiles = []

    def save(self, seed, actions, ghost_episode_id=None, *, input_profile="standard"):
        profiles.append(input_profile)
        return {"saved": True}

    monkeypatch.setattr(RacingService, "save_human", save)
    client = TestClient(app)
    for extra in [{}, {"input_profile": "responsive"}]:
        assert (
            client.post(
                "/api/gameplay/racing/human", json={"actions": [CONTROL], **extra}
            ).status_code
            == 201
        )
    assert profiles == ["standard", "responsive"]


@pytest.mark.parametrize("invalid", [True, "1", float("nan"), float("inf"), -1, 1.001])
def test_responsive_controls_reject_invalid_values_before_artifacts(
    session, tmp_path, invalid
):
    service = RacingService(session, tmp_path / "runs")
    with pytest.raises(ValueError):
        service.save_human(
            7, [{**CONTROL, "throttle": invalid}], input_profile="responsive"
        )
    assert service.list_episodes() == []
    assert not (tmp_path / "runs").exists()


def test_service_bounds_and_unknown_profile_reject_before_artifacts(session, tmp_path):
    service = RacingService(session, tmp_path / "runs")
    for profile, actions in [
        ("responsive", [CONTROL] * 7201),
        ("standard", [CONTROL] * 601),
        ("unknown", [CONTROL]),
        ("responsive", [{**CONTROL, "boost": 1.0}]),
    ]:
        with pytest.raises(ValueError):
            service.save_human(7, actions, input_profile=profile)
    assert service.list_episodes() == []
    assert not (tmp_path / "runs").exists()


@NODE
@pytest.mark.integration
def test_responsive_replays_each_tick_with_frozen_policy_and_same_engine(
    session, tmp_path
):
    service = RacingService(session, tmp_path / "runs")
    row = service.save_human(7, [CONTROL] * 4, input_profile="responsive")
    assert row.state == "completed"
    replay = service.replay(row.episode_id)
    assert (
        replay.config.tick_rate,
        replay.config.ticks_per_action,
        replay.config.max_ticks,
    ) == (60, 1, 7200)
    assert replay.result.simulation_ticks == 4
    assert replay.result.inference_seconds == 0
    assert [f.observation.tick for f in replay.frames if f.action] == [1, 2, 3, 4]
    expected = {
        "input_profile": "responsive",
        "policy_version": "human-keyboard.v1",
        "steering_sensitivity": 3,
        "steering_gravity": 3,
        "steering_snap": True,
        "input_cadence_hz": 60,
    }
    for key, value in expected.items():
        assert row.policy_json[key] == value
        assert replay.policy_provenance[key] == value
    with RacingEnvironment() as env:
        verified = verify_replay(
            tmp_path / "runs" / row.episode_id / "gameplay" / "replay.json", env
        )
        assert verified.environment_id == "tidal-ring"
        assert (
            verified.environment_provenance["engine_sha256"]
            == env.provenance["engine_sha256"]
        )
    legacy = service.save_human(7, [CONTROL])
    assert service.replay(legacy.episode_id).config.ticks_per_action == 12
    assert service._config(service._new(7, "model", "test")).ticks_per_action == 12


@NODE
@pytest.mark.integration
def test_responsive_human_is_eligible_ghost_and_legacy_link_is_visual_only(
    session, tmp_path
):
    service = RacingService(session, tmp_path / "runs")
    legacy = service.create_calibration()
    human = service.save_human(
        7, [CONTROL] * 220, legacy.episode_id, input_profile="responsive"
    )
    source = service.ghost_reference(human.episode_id, 7)
    assert source["recording"]["config"]["ticks_per_action"] == 1
    assert human.policy_json["ghost_ticks_per_action"] == 12
    assert human.policy_json["ghost_comparison_scope"] == "visual_only"
    assert (
        service.replay(human.episode_id).policy_provenance["ghost_comparison_scope"]
        == "visual_only"
    )


@NODE
@pytest.mark.integration
@pytest.mark.parametrize(
    "corruption", ["model", "profile", "cadence", "engine", "state"]
)
def test_responsive_ghost_rejects_false_profile_or_corrupt_replay(
    session, tmp_path, corruption
):
    service = RacingService(session, tmp_path / "runs")
    human = service.save_human(7, [CONTROL] * 220, input_profile="responsive")
    path = tmp_path / "runs" / human.episode_id / "gameplay" / "replay.json"
    data = json.loads(path.read_text())
    if corruption == "model":
        human.controller = "model"
        service._save(human)
    elif corruption == "profile":
        data["policy_provenance"]["input_profile"] = "standard"
    elif corruption == "cadence":
        data["config"]["ticks_per_action"] = 2
    elif corruption == "engine":
        data["environment_provenance"]["engine_sha256"] = "f" * 64
    else:
        data["frames"][200]["observation"]["state"]["x"] += 1
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        service.ghost_reference(human.episode_id, 7)
