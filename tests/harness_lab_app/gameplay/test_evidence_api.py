"""Analysis and evidence routes preserve session, identity and bounded-file rules."""

import csv
import io

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from harness_lab_app.db import get_session
from harness_lab_app.gameplay import evidence_api as module
from harness_lab_app.gameplay.contracts import Action, EpisodeConfig, PolicyReply
from harness_lab_app.gameplay.fixture import LineWorld
from harness_lab_app.gameplay.racing_service import RacingService
from harness_lab_app.gameplay.runner import run_episode
from harness_lab_app.models import GameplayEpisode


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as value:
        yield value
    engine.dispose()


def client_with_episode(session, tmp_path, monkeypatch):
    ident = "race-" + "d" * 20
    directory = tmp_path / ident / "gameplay"

    def policy(observation, timeout):
        return PolicyReply(
            action_json=Action(
                observation_id=observation.observation_id, controls={"move": 1.0}
            ).model_dump_json()
        )

    run_episode(LineWorld(), policy, EpisodeConfig(episode_id=ident, seed=7), directory)
    session.add(
        GameplayEpisode(episode_id=ident, seed=7, controller="model", model="fixture")
    )
    session.commit()
    monkeypatch.setattr(
        module, "RacingService", lambda value: RacingService(value, tmp_path)
    )
    app = FastAPI()
    app.include_router(module.router)
    app.dependency_overrides[get_session] = lambda: session
    return TestClient(app), ident, directory


def test_analysis_and_csv_reuse_one_recording(session, tmp_path, monkeypatch):
    client, ident, _ = client_with_episode(session, tmp_path, monkeypatch)
    base = "/api/gameplay/racing/episodes/" + ident
    response = client.get(base + "/analysis")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["episode_id"] == ident
    assert response.json()["schema_version"] == "racing-analysis.v1"
    download = client.get(base + "/analysis.csv")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/csv")
    assert len(list(csv.DictReader(io.StringIO(download.text)))) == 2
    assert client.get(base + "/frames/0.png").status_code == 404
    assert client.get(base + "/frames/-1.png").status_code == 404


def test_unknown_corrupt_and_missing_evidence_fail_clearly(
    session, tmp_path, monkeypatch
):
    client, ident, directory = client_with_episode(session, tmp_path, monkeypatch)
    base = "/api/gameplay/racing/episodes/"
    assert client.get(base + "race-" + "f" * 20 + "/analysis").status_code == 404
    (directory / "replay.json").write_text("{}")
    assert client.get(base + ident + "/analysis").status_code == 422
    (directory / "replay.json").unlink()
    assert client.get(base + ident + "/analysis").status_code == 404


def test_evidence_routes_require_existing_session(monkeypatch):
    import harness_lab_app.session_middleware as gate
    from harness_lab_app.api import create_app

    monkeypatch.setattr(gate, "auth_enabled", lambda: True)
    client = TestClient(create_app())
    assert (
        client.post(
            "/api/gameplay/racing/comparisons/analysis",
            json={"episode_ids": ["race-" + "a" * 20]},
        ).status_code
        == 401
    )
    for prefix in ("episodes", "comparisons/episodes"):
        for suffix in ("analysis", "analysis.csv", "frames/0.png"):
            assert (
                client.get(
                    "/api/gameplay/racing/"
                    + prefix
                    + "/race-"
                    + "a" * 20
                    + "/"
                    + suffix
                ).status_code
                == 401
            )


def test_execution_evidence_is_optional_and_corruption_does_not_hide_replay(
    session, tmp_path, monkeypatch
):
    from datetime import UTC, datetime, timedelta

    from harness_lab_app.gameplay.evidence import read_recording
    from harness_lab_app.gameplay.execution import write_execution

    client, ident, directory = client_with_episode(session, tmp_path, monkeypatch)
    path = directory / "execution.json"
    replay = read_recording(directory / "replay.json", ident)
    start = datetime(2026, 12, 4, 12, tzinfo=UTC)
    write_execution(
        path,
        replay,
        started_at=start,
        finished_at=start + timedelta(seconds=5),
        created_at=start - timedelta(seconds=2),
        execution_seconds=5.0,
    )
    response = client.get("/api/gameplay/racing/episodes/" + ident + "/analysis")
    assert response.json()["execution"]["status"] == "recorded"
    assert response.json()["timing"]["worker_execution_seconds"] == 5.0
    assert response.json()["timing"]["queue_seconds"] == 2.0
    path.write_text("{}")
    response = client.get("/api/gameplay/racing/episodes/" + ident + "/analysis")
    assert response.status_code == 200
    assert response.json()["execution"]["status"] == "invalid"
    assert response.json()["timing"]["worker_execution_seconds"] is None
