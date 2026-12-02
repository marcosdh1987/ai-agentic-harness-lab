"""Frozen comparison recovery uses synthetic policies, never model inference."""

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from harness_lab_app.gameplay.comparison import CONDITION, ComparisonStore


@pytest.mark.parametrize("with_auth", [False, True])
@pytest.mark.parametrize("state", ["blocked", "running", "loading", "failed"])
def test_recovery_only_retries_auth_blocked_entries(
    tmp_path, monkeypatch, with_auth, state
):
    script = Path(__file__).resolve().parents[3] / "scripts/racing_comparison.py"
    spec = importlib.util.spec_from_file_location("comparison_driver", script)
    assert spec is not None and spec.loader is not None
    driver = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(driver)
    condition = {**CONDITION, "engine_sha256": "test-engine"}
    finished = {"state": "finalized", "episode_id": "compare-" + "a" * 20}
    blocked = {
        "state": state,
        "provider": "codex-subscription",
        "episode_id": "compare-" + "b" * 20,
    }
    store = ComparisonStore(tmp_path)
    store.write({"condition": condition, "competitors": [finished, blocked]})

    class Environment:
        def __init__(self):
            self.provenance = {"engine_sha256": "test-engine"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def reset(self, seed):
            pass

    monkeypatch.setattr(driver, "BenchmarkEnvironment", lambda **_kwargs: Environment())
    monkeypatch.setattr(driver, "LMStudioServer", lambda *_args: None)
    monkeypatch.setattr(
        driver.argparse.ArgumentParser,
        "parse_args",
        lambda _self: SimpleNamespace(
            root=tmp_path,
            runtime="unused",
            lmstudio="unused",
            codex_auth=tmp_path / "auth" if with_auth else None,
            calibrate=False,
        ),
    )
    import harness_lab_app.gameplay.codex_policy as codex

    policy = object()
    monkeypatch.setattr(codex, "CodexGameplayPolicy", lambda *_args, **_kwargs: policy)
    attempts = []

    def attempt(store, document, entry, selected_policy, runtime):
        assert selected_policy is policy
        attempts.append(entry["episode_id"])
        entry["state"] = "finalized"

    monkeypatch.setattr(driver, "run_attempt", attempt)
    if state == "blocked":
        driver.main()
    else:
        with pytest.raises(RuntimeError, match="explicit journal recovery"):
            driver.main()
    result = store.current()
    assert result["competitors"][0] == finished
    assert attempts == (
        [blocked["episode_id"]] if with_auth and state == "blocked" else []
    )
    assert result["state"] == (
        "failed" if state != "blocked" else "completed" if with_auth else "blocked"
    )
    assert not (tmp_path / "driver.pid").exists()
