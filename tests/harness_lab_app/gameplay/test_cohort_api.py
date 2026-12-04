"""A selection is explicit, bounded, read-only, and never silently drops artifacts."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from harness_lab_app.gameplay import evidence_api as module
from harness_lab_app.gameplay.comparison import ComparisonStore
from harness_lab_app.gameplay.contracts import Action, EpisodeConfig, PolicyReply
from harness_lab_app.gameplay.fixture import LineWorld
from harness_lab_app.gameplay.runner import run_episode


def client_and_ids(tmp_path, monkeypatch):
    store = ComparisonStore(tmp_path)
    ids = ["compare-" + "a" * 20, "compare-" + "b" * 20]

    def policy(observation, timeout):
        return PolicyReply(
            action_json=Action(
                observation_id=observation.observation_id, controls={"move": 1.0}
            ).model_dump_json()
        )

    for ident in ids:
        run_episode(
            LineWorld(),
            policy,
            EpisodeConfig(episode_id=ident, seed=7),
            store.path(ident).parent,
        )
    monkeypatch.setattr(module, "ComparisonStore", lambda: store)
    app = FastAPI()
    app.include_router(module.router)
    return TestClient(app), ids, store


def test_cohort_reports_selection_and_missing_evidence(tmp_path, monkeypatch):
    client, ids, _ = client_and_ids(tmp_path, monkeypatch)
    response = client.post(
        "/api/gameplay/racing/comparisons/analysis",
        json={"episode_ids": [*ids, "compare-" + "c" * 20]},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["schema_version"] == "racing-cohort.v1"
    assert data["selection"]["requested_episode_count"] == 3
    assert data["selection"]["excluded_episode_count"] == 3
    assert any(item["code"] == "missing_recording" for item in data["excluded"])
    assert response.headers["cache-control"] == "no-store"


def test_selection_limits_duplicates_and_paths_are_rejected(tmp_path, monkeypatch):
    client, ids, _ = client_and_ids(tmp_path, monkeypatch)
    for selection in (
        [],
        [ids[0], ids[0]],
        ["../secret"],
        ["compare-" + format(n, "020x") for n in range(17)],
    ):
        assert (
            client.post(
                "/api/gameplay/racing/comparisons/analysis",
                json={"episode_ids": selection},
            ).status_code
            == 422
        )


def test_aggregate_replay_read_budget_is_enforced(tmp_path, monkeypatch):
    client, ids, store = client_and_ids(tmp_path, monkeypatch)
    monkeypatch.setattr(
        module, "MAX_COHORT_BYTES", store.path(ids[0]).stat().st_size + 1
    )
    response = client.post(
        "/api/gameplay/racing/comparisons/analysis", json={"episode_ids": ids}
    )
    assert response.status_code == 413


def test_corrupt_recording_is_a_visible_exclusion(tmp_path, monkeypatch):
    client, ids, store = client_and_ids(tmp_path, monkeypatch)
    store.path(ids[1]).write_text("{}")
    data = client.post(
        "/api/gameplay/racing/comparisons/analysis", json={"episode_ids": ids}
    ).json()
    assert any(
        item["episode_id"] == ids[1] and item["code"] == "invalid_recording"
        for item in data["excluded"]
    )


def test_corrupt_bytes_also_exhaust_the_shared_read_budget(tmp_path, monkeypatch):
    client, ids, store = client_and_ids(tmp_path, monkeypatch)
    store.path(ids[0]).write_text("{" * 200)
    monkeypatch.setattr(
        module, "MAX_COHORT_BYTES", store.path(ids[1]).stat().st_size + 100
    )
    response = client.post(
        "/api/gameplay/racing/comparisons/analysis", json={"episode_ids": ids}
    )
    assert response.status_code == 413


def test_reported_read_bytes_include_corrupt_evidence(tmp_path, monkeypatch):
    client, ids, store = client_and_ids(tmp_path, monkeypatch)
    store.path(ids[0]).write_text("{}")
    expected = sum(store.path(ident).stat().st_size for ident in ids)
    data = client.post(
        "/api/gameplay/racing/comparisons/analysis", json={"episode_ids": ids}
    ).json()
    assert data["selection"]["replay_bytes_read"] == expected
