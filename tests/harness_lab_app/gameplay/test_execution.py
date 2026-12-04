"""Worker clocks are measured independently of simulation and inference clocks."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import ClassVar

import pytest

from harness_lab_app.gameplay.contracts import EpisodeConfig, PolicyReply
from harness_lab_app.gameplay.execution import load_execution, write_execution
from harness_lab_app.gameplay.fixture import LineWorld
from harness_lab_app.gameplay.racing_service import RacingService
from harness_lab_app.gameplay.runner import run_episode


@pytest.fixture
def replay(tmp_path):
    def policy(observation, timeout):
        return PolicyReply(
            action_json=json.dumps(
                {
                    "observation_id": observation.observation_id,
                    "controls": {"move": 1.0},
                }
            )
        )

    return run_episode(
        LineWorld(),
        policy,
        EpisodeConfig(episode_id="execution", seed=7),
        tmp_path / "episode",
    )


def write(path, replay, **overrides):
    start = datetime(2026, 12, 4, 12, tzinfo=UTC)
    write_execution(
        path,
        replay,
        **{
            "started_at": start,
            "finished_at": start + timedelta(seconds=12),
            "created_at": start - timedelta(seconds=5),
            "execution_seconds": 10.0,
            **overrides,
        },
    )


def test_timing_keeps_monotonic_execution_and_wallclock_queue_separate(
    tmp_path, replay
):
    path = tmp_path / "execution.json"
    assert load_execution(path, replay) is None
    write(path, replay)
    timing = load_execution(path, replay)
    assert timing.execution_seconds == 10.0
    assert timing.queue_seconds == 5.0
    assert (timing.finished_at - timing.started_at).total_seconds() == 12.0
    assert timing.clock_issues == []
    assert timing.schema_version == "racing-execution.v1"
    assert (
        timing.canonical_replay_sha256
        == hashlib.sha256(
            json.dumps(
                replay.model_dump(mode="json"),
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        ).hexdigest()
    )
    with pytest.raises(FileExistsError):
        write(path, replay)


def test_queue_clock_reversal_is_missing_not_a_zero_duration(tmp_path, replay):
    path = tmp_path / "execution.json"
    start = datetime(2026, 12, 4, 12, tzinfo=UTC)
    # SQLite returns UTC dates without tzinfo; this conversion is explicit.
    write(
        path,
        replay,
        created_at=(start + timedelta(seconds=1)).replace(tzinfo=None),
        finished_at=start - timedelta(seconds=2),
    )
    timing = load_execution(path, replay)
    assert timing.execution_seconds == 10.0
    assert timing.queue_seconds is None
    assert timing.clock_issues == [
        "created_after_worker_start",
        "finished_before_worker_start",
    ]


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", "unknown"),
        ("episode_id", "other"),
        ("canonical_replay_sha256", "0" * 64),
        ("execution_seconds", -1),
        ("execution_seconds", True),
        ("execution_seconds", float("inf")),
        ("queue_seconds", -1),
        ("started_at", "not-a-timestamp"),
        ("started_at", "2026-12-04T12:00:00"),
        ("extra", "unexpected"),
    ],
)
def test_corrupt_or_foreign_sidecar_fails_closed(tmp_path, replay, field, value):
    path = tmp_path / "execution.json"
    write(path, replay)
    data = json.loads(path.read_text())
    data[field] = value
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_execution(path, replay)


def test_sidecar_is_bound_to_replay_content_and_bounded(tmp_path, replay):
    path = tmp_path / "execution.json"
    write(path, replay)
    changed = replay.model_copy(deep=True)
    changed.policy_provenance["requested_model"] = "different"
    with pytest.raises(ValueError, match="replay"):
        load_execution(path, changed)
    path.write_bytes(b" " * (16 * 1024 + 1))
    with pytest.raises(ValueError, match="size"):
        load_execution(path, replay)


def test_failed_atomic_write_keeps_no_partial_artifact(tmp_path, replay, monkeypatch):
    import harness_lab_app.gameplay.execution as module

    def fail(*args):
        raise OSError("disk unavailable")

    monkeypatch.setattr(module.os, "link", fail)
    with pytest.raises(OSError):
        write(tmp_path / "execution.json", replay)
    assert not list(tmp_path.glob("*.tmp"))
    assert not (tmp_path / "execution.json").exists()


@pytest.mark.parametrize(
    "outcome,artifact_failure",
    [
        ("completed", False),
        ("completed", True),
        ("provider_error", False),
        ("cancelled", False),
        ("wall_budget_exhausted", False),
    ],
)
def test_service_records_execution_without_overwriting_game_result(
    session, tmp_path, monkeypatch, outcome, artifact_failure
):
    import harness_lab_app.gameplay.racing_service as module

    now = 10.0
    start = datetime(2026, 12, 4, 12, tzinfo=UTC)

    class Environment(LineWorld):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            nonlocal now
            now += 100.0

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
            nonlocal now
            now += 2.0
            if outcome == "provider_error":
                raise ConnectionError
            if outcome == "cancelled":
                service.cancel(row.episode_id)
            if outcome == "wall_budget_exhausted":
                now = 610.0
            return PolicyReply(
                action_json=json.dumps(
                    {
                        "observation_id": observation.observation_id,
                        "controls": {"move": 1.0},
                    }
                )
            )

    monkeypatch.setattr(module, "time", SimpleNamespace(monotonic=lambda: now))
    monkeypatch.setattr(module, "utc_now", lambda: start + timedelta(seconds=now - 10))

    def connect(*args):
        nonlocal now
        now += 3.0
        return Policy()

    monkeypatch.setattr(module.LMStudioPolicy, "connect", connect)
    if artifact_failure:

        def fail(*args, **kwargs):
            raise OSError("private filesystem path")

        monkeypatch.setattr(module, "write_execution", fail)
    service = Service(session, tmp_path)
    row = service._new(7, "model", "test")
    row.created_at = start - timedelta(seconds=3)
    row.policy_json = {"instance_id": "test"}
    service._save(row)
    service.execute(row.episode_id)
    row = service.get(row.episode_id)
    assert row.state == (
        "completed"
        if outcome == "completed"
        else "cancelled"
        if outcome == "cancelled"
        else "failed"
    )
    assert row.result_json["status"] == outcome
    path = tmp_path / row.episode_id / "gameplay" / "execution.json"
    if artifact_failure:
        assert "Execution timing could not be saved" in row.failure_reason
        assert "private" not in row.failure_reason
        assert not path.exists()
    else:
        timing = load_execution(path, service.replay(row.episode_id))
        assert timing.execution_seconds == (
            7.0
            if outcome == "completed"
            else 600.0
            if outcome == "wall_budget_exhausted"
            else 5.0
        )
        assert timing.queue_seconds == 3.0
        assert row.failure_reason == (
            "" if outcome == "completed" else "Episode stopped: " + outcome
        )
    # Duplicate delivery must leave the original timing intact.
    before = path.read_bytes() if path.exists() else None
    service.execute(row.episode_id)
    assert (path.read_bytes() if path.exists() else None) == before


def test_missing_schema_and_unlabelled_queue_are_corrupt(tmp_path, replay):
    path = tmp_path / "execution.json"
    write(path, replay)
    data = json.loads(path.read_text())
    for modified in (
        {key: value for key, value in data.items() if key != "schema_version"},
        {**data, "queue_seconds": None},
    ):
        path.write_text(json.dumps(modified))
        with pytest.raises(ValueError):
            load_execution(path, replay)
