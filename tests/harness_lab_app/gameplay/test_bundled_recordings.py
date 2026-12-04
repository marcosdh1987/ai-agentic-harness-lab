"""Small shipped checkpoints seed fresh studios without replacing local evidence."""

import gzip
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness_lab_app.gameplay import comparison, recordings
from harness_lab_app.gameplay.comparison import BenchmarkEnvironment, ComparisonStore
from harness_lab_app.gameplay.contracts import EpisodeCancelled, EpisodeConfig
from harness_lab_app.gameplay.runner import run_episode


def test_shipped_pack_contains_three_real_models_scripted_and_verified_human(
    tmp_path, monkeypatch
):
    from harness_lab_app.gameplay import bundled_recordings as bundle

    root = Path(__file__).resolve().parents[3]
    settings = SimpleNamespace(repo_root=root, data_runs_dir=tmp_path / "human-runs")
    monkeypatch.setattr(bundle, "get_settings", lambda: settings)
    monkeypatch.setattr(comparison, "get_settings", lambda: settings)
    store = ComparisonStore(tmp_path / "studio")
    replays = bundle.ensure_bundled_recordings(store)
    assert len(replays) == 5
    assert {
        r.policy_provenance["requested_model"]
        for r in replays
        if "requested_model" in r.policy_provenance
    } == {"google/gemma-4-e4b", "qwen/qwen3.5-9b", "prism-ml/bonsai-27b"}
    human = next(
        r
        for r in replays
        if r.policy_provenance.get("controller") == "human-recorded-controls"
    )
    assert human.result.metrics["finished"] == 1
    assert human.result.metrics["finish_time_seconds"] == pytest.approx(15.25)
    assert human.config.ticks_per_action == 1
    assert human.policy_provenance["policy_version"] == "human-keyboard.v1"
    default = bundle.default_comparison(store)
    assert default is not None and default["mixed_recording_rules"] is True
    assert len(default["competitors"]) == 5
    from harness_lab_app.gameplay.recordings import make_selection

    compatible_ids = [r.config.episode_id for r in replays[:4]]
    assert len(make_selection(store, compatible_ids)["competitors"]) == 4


@pytest.fixture
def demo_pack(tmp_path, monkeypatch):
    ident = "compare-" + "d" * 20

    def stop(*_args):
        raise EpisodeCancelled()

    with BenchmarkEnvironment(runtime_url="") as env:
        replay = run_episode(
            env,
            stop,
            EpisodeConfig(
                episode_id=ident,
                seed=7,
                tick_rate=60,
                ticks_per_action=30,
                max_ticks=3780,
            ),
            tmp_path / "source",
            policy_provenance={
                "controller": "scripted-calibration",
                "model_call": False,
            },
        )
    source = tmp_path / "repo" / "benchmarks/racing-recordings-v1/checkpoints.json.gz"
    source.parent.mkdir(parents=True)
    source.write_bytes(
        gzip.compress(
            json.dumps(
                {
                    "version": "racing-demo.v1",
                    "recordings": [replay.model_dump(mode="json")],
                }
            ).encode(),
            mtime=0,
        )
    )
    from harness_lab_app.gameplay import bundled_recordings as bundle

    monkeypatch.setattr(
        bundle,
        "get_settings",
        lambda: type("Settings", (), {"repo_root": tmp_path / "repo"})(),
    )
    monkeypatch.setattr(
        bundle, "BenchmarkEnvironment", lambda: BenchmarkEnvironment(runtime_url="")
    )
    return bundle, source, replay


def test_fresh_http_defaults_and_direct_replay(demo_pack, tmp_path, monkeypatch):
    bundle, source, replay = demo_pack
    store = ComparisonStore(tmp_path / "studio")
    monkeypatch.setattr(comparison, "ComparisonStore", lambda: store)
    assert (
        comparison.current_comparison()["competitors"][0]["episode_id"]
        == replay.config.episode_id
    )
    assert comparison.comparison_replay(replay.config.episode_id) == replay
    assert not (store.root / "current.json").exists()
    assert not (store.root / "selection.json").exists()
    assert bundle.ensure_bundled_recordings(store, source) == (replay,)


@pytest.mark.parametrize("filename", ["current.json", "selection.json"])
def test_existing_session_wins(demo_pack, tmp_path, monkeypatch, filename):
    _, _, _ = demo_pack
    store = ComparisonStore(tmp_path / "studio")
    store.root.mkdir()
    saved = {"state": "user-owned", "competitors": []}
    (store.root / filename).write_text(json.dumps(saved))
    monkeypatch.setattr(comparison, "ComparisonStore", lambda: store)
    assert comparison.current_comparison() == saved
    assert json.loads((store.root / filename).read_text()) == saved


def test_preserve_existing_recording_and_interrupted_journal(demo_pack, tmp_path):
    bundle, source, replay = demo_pack
    store = ComparisonStore(tmp_path / "studio")
    path = store.path(replay.config.episode_id)
    path.parent.mkdir(parents=True)
    journal = path.parent / "journal.jsonl"
    journal.write_text("interrupted")
    assert bundle.ensure_bundled_recordings(store, source) == ()
    assert journal.read_text() == "interrupted"
    assert not path.exists()
    path.write_text("user-owned")
    assert bundle.ensure_bundled_recordings(store, source) == ()
    assert path.read_text() == "user-owned"


@pytest.mark.parametrize("damage", ["id", "condition", "version", "expanded", "engine"])
def test_invalid_pack_fails_before_installation(demo_pack, tmp_path, damage):
    bundle, source, _ = demo_pack
    data = json.loads(gzip.decompress(source.read_bytes()))
    if damage == "id":
        data["recordings"][0]["config"]["episode_id"] = "../escape"
    elif damage == "condition":
        data["recordings"][0]["config"]["seed"] = 8
    elif damage == "version":
        data["version"] = "future"
    elif damage == "engine":
        data["recordings"][0]["environment_provenance"]["engine_sha256"] = "bad"
    else:
        data["padding"] = "x" * (3 * 1024 * 1024)
    source.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))
    store = ComparisonStore(tmp_path / "studio")
    with pytest.raises(ValueError):
        bundle.ensure_bundled_recordings(store, source)
    assert not store.root.exists()


def test_missing_pack_is_empty(tmp_path):
    from harness_lab_app.gameplay.bundled_recordings import ensure_bundled_recordings

    assert (
        ensure_bundled_recordings(
            ComparisonStore(tmp_path / "studio"), tmp_path / "missing.gz"
        )
        == ()
    )


def test_repeated_polls_do_not_repeat_simulation(demo_pack, tmp_path, monkeypatch):
    bundle, source, replay = demo_pack
    store = ComparisonStore(tmp_path / "studio")
    assert bundle.ensure_bundled_recordings(store, source) == (replay,)

    def no_runtime():
        pytest.fail("Previously verified checkpoints must not reopen the runtime")

    monkeypatch.setattr(bundle, "BenchmarkEnvironment", no_runtime)
    assert bundle.ensure_bundled_recordings(store, source) == (replay,)


def test_compressed_limit_rejected_before_decompression(demo_pack, tmp_path):
    bundle, source, _ = demo_pack
    source.write_bytes(b"x" * (bundle.MAX_COMPRESSED + 1))
    with pytest.raises(ValueError, match="compressed size limit"):
        bundle.ensure_bundled_recordings(ComparisonStore(tmp_path / "studio"), source)


def test_corrupt_trajectory_is_not_installed(demo_pack, tmp_path):
    bundle, source, _ = demo_pack
    data = json.loads(gzip.decompress(source.read_bytes()))
    data["recordings"][0]["result"]["simulation_ticks"] = 30
    source.write_bytes(gzip.compress(json.dumps(data).encode(), mtime=0))
    store = ComparisonStore(tmp_path / "studio")
    with pytest.raises(ValueError, match="Result mismatch"):
        bundle.ensure_bundled_recordings(store, source)
    assert not store.root.exists()


def test_mixed_demo_verifies_each_ruleset_without_relaxing_user_sessions(
    demo_pack, tmp_path, monkeypatch
):
    bundle, source, _ = demo_pack
    from harness_lab_app.gameplay.racing import RacingEnvironment

    def stop(*_args):
        raise EpisodeCancelled()

    with RacingEnvironment(runtime_url="") as env:
        human = run_episode(
            env,
            stop,
            EpisodeConfig(
                episode_id="race-" + "e" * 20,
                seed=7,
                tick_rate=60,
                ticks_per_action=12,
                max_ticks=7200,
            ),
            tmp_path / "human",
            policy_provenance={
                "controller": "human-recorded-controls",
                "model_call": False,
            },
        )
    monkeypatch.setattr(
        comparison,
        "get_settings",
        lambda: type("Settings", (), {"data_runs_dir": tmp_path / "user-runs"})(),
    )
    document = json.loads(gzip.decompress(source.read_bytes()))
    document["recordings"].append(human.model_dump(mode="json"))
    source.write_bytes(gzip.compress(json.dumps(document).encode(), mtime=0))
    store = ComparisonStore(tmp_path / "studio")
    selected = bundle.default_comparison(store)
    assert selected["mixed_recording_rules"] is True
    assert len(selected["competitors"]) == 2
    with pytest.raises(ValueError, match="same engine"):
        recordings.compatible_condition(selected["competitors"])


@pytest.mark.parametrize("drift,accepted", [(1e-12, True), (1e-6, False)])
def test_bundled_verification_tolerates_only_float_roundoff(
    demo_pack, tmp_path, monkeypatch, drift, accepted
):
    bundle, source, replay = demo_pack

    class RoundedEnvironment(BenchmarkEnvironment):
        def __init__(self):
            super().__init__(runtime_url="")

        def state(self):
            return {**super().state(), "heading": super().state()["heading"] + drift}

    monkeypatch.setattr(bundle, "BenchmarkEnvironment", RoundedEnvironment)
    bundle._verified.cache_clear()
    store = ComparisonStore(tmp_path / "studio")
    if accepted:
        assert bundle.ensure_bundled_recordings(store, source) == (replay,)
    else:
        with pytest.raises(ValueError):
            bundle.ensure_bundled_recordings(store, source)
        assert not store.root.exists()


def test_responsive_bundle_requires_frozen_human_provenance(tmp_path):
    from harness_lab_app.gameplay import bundled_recordings as bundle

    root = Path(__file__).resolve().parents[3]
    document = json.loads(
        gzip.decompress(
            (root / "benchmarks/racing-recordings-v1/checkpoints.json.gz").read_bytes()
        )
    )
    human = next(
        item
        for item in document["recordings"]
        if item["config"]["ticks_per_action"] == 1
    )
    human["policy_provenance"].pop("policy_version")
    source = tmp_path / "invalid.json.gz"
    source.write_bytes(gzip.compress(json.dumps(document).encode()))
    with pytest.raises(ValueError, match="provenance mismatch"):
        bundle.ensure_bundled_recordings(ComparisonStore(tmp_path / "studio"), source)
