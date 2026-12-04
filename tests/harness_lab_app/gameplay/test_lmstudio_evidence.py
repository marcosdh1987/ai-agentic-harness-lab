"""Exact text HTTP timing and evidence survive provider failures."""

import hashlib
import json
import time
import urllib.error

import pytest

from harness_lab_app.gameplay import lmstudio
from harness_lab_app.gameplay.contracts import DecisionFailure, EpisodeConfig
from harness_lab_app.gameplay.fixture import LineWorld
from harness_lab_app.gameplay.replay import observe
from harness_lab_app.local_tuning.servers import LMStudioServer


def observation():
    env = LineWorld()
    env.reset(7)
    return observe(env, EpisodeConfig(episode_id="text-evidence", seed=7), 0)


def policy():
    return lmstudio.LMStudioPolicy(
        LMStudioServer("http://unused"), "frozen-model", "loaded-instance", {}, {}
    )


def test_http_timer_excludes_prompt_construction_and_hashes_exact_request(monkeypatch):
    now = [100.0]
    seen = []
    current = observation()
    dump = type(current).model_dump_json

    def expensive_dump(self, *args, **kwargs):
        now[0] += 50
        return dump(self, *args, **kwargs)

    def request(url, timeout, payload):
        seen.append(payload)
        now[0] += 0.125
        return {
            "model": "reported-model",
            "choices": [
                {"message": {"content": "raw action"}, "finish_reason": "length"}
            ],
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 4,
                "completion_tokens_details": {"reasoning_tokens": 2},
            },
        }

    monkeypatch.setattr(type(current), "model_dump_json", expensive_dump)
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monkeypatch.setattr(lmstudio, "get_json", request)
    reply = policy()(current, 3)
    assert reply.action_json == "raw action"
    assert reply.provenance["inference_seconds"] == 0.125
    assert reply.provenance["observation_mode"] == "text"
    assert reply.provenance["model_call"] is True
    assert (
        reply.provenance["request_sha256"]
        == hashlib.sha256(
            json.dumps(seen[0], sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
    )
    assert reply.provenance["finish_reason"] == "length"
    assert reply.provenance["response_model"] == "reported-model"
    assert reply.provenance["reasoning_tokens"] == 2
    assert reply.provenance["policy_version"] == "structured-action.v2"


@pytest.mark.parametrize(
    "error,outcome",
    [
        (TimeoutError("SECRET"), "timeout"),
        (urllib.error.URLError(TimeoutError("SECRET")), "timeout"),
        (urllib.error.URLError("SECRET"), "provider_error"),
        (ValueError("SECRET"), "provider_error"),
    ],
)
def test_http_failure_keeps_safe_timing_without_retry(monkeypatch, error, outcome):
    now = [2.0]
    calls = []

    def request(*args):
        calls.append(args)
        now[0] += 0.25
        raise error

    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monkeypatch.setattr(lmstudio, "get_json", request)
    with pytest.raises(DecisionFailure) as caught:
        policy()(observation(), 3)
    evidence = caught.value.provenance
    assert caught.value.outcome == outcome
    assert "SECRET" not in str(caught.value)
    assert "SECRET" not in json.dumps(evidence)
    assert evidence["inference_seconds"] == 0.25
    assert evidence["model_call"] is True
    assert evidence["observation_mode"] == "text"
    assert evidence["instance_id"] == "loaded-instance"
    assert len(evidence["request_sha256"]) == 64
    assert len(calls) == 1


@pytest.mark.parametrize(
    "response",
    [
        {"error": "SECRET"},
        {"choices": []},
        {"choices": [{"message": {"content": ["bad"]}}]},
    ],
)
def test_invalid_provider_response_keeps_http_evidence(monkeypatch, response):
    calls = []

    def request(*args):
        calls.append(args)
        return response

    monkeypatch.setattr(lmstudio, "get_json", request)
    with pytest.raises(DecisionFailure) as caught:
        policy()(observation(), 3)
    assert caught.value.outcome == "provider_error"
    assert caught.value.provenance["inference_seconds"] >= 0
    assert caught.value.provenance["model_call"] is True
    assert len(calls) == 1


@pytest.mark.parametrize(
    "invalid",
    [
        float("nan"),
        float("inf"),
        float("-inf"),
        True,
        "10",
        {"nested": float("nan")},
        [1],
    ],
)
def test_invalid_optional_facts_never_destroy_valid_episode(
    tmp_path, monkeypatch, invalid
):
    from harness_lab_app.gameplay.runner import run_episode

    def request(url, timeout, body):
        observation_id = body["response_format"]["json_schema"]["schema"]["properties"][
            "observation_id"
        ]["const"]
        return {
            "model": invalid,
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "observation_id": observation_id,
                                "controls": {"move": 1.0},
                            }
                        )
                    },
                    "finish_reason": invalid,
                }
            ],
            "usage": {
                "prompt_tokens": invalid,
                "completion_tokens": 4,
                "completion_tokens_details": {"reasoning_tokens": invalid},
            },
        }

    monkeypatch.setattr(lmstudio, "get_json", request)
    replay = run_episode(
        LineWorld(),
        policy(),
        EpisodeConfig(episode_id="safe-facts", seed=7),
        tmp_path / "episode",
    )
    assert replay.result.status == "completed"
    assert (tmp_path / "episode" / "replay.json").is_file()
    json.dumps(replay.model_dump(mode="json"), allow_nan=False)
    facts = replay.frames[0].provenance
    assert facts["prompt_tokens"] is None
    assert facts["completion_tokens"] == 4
    assert facts["reasoning_tokens"] is None
    expected_text = (
        invalid if isinstance(invalid, str) and 0 < len(invalid) <= 200 else None
    )
    assert facts["response_model"] == expected_text
    assert facts["finish_reason"] == expected_text


@pytest.mark.parametrize(
    "usage", [[], [float("nan")], True, "bad", {"completion_tokens_details": []}]
)
def test_malformed_optional_usage_still_applies_valid_action(
    tmp_path, monkeypatch, usage
):
    from harness_lab_app.gameplay.runner import run_episode

    def request(url, timeout, body):
        observation_id = body["response_format"]["json_schema"]["schema"]["properties"][
            "observation_id"
        ]["const"]
        return {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "observation_id": observation_id,
                                "controls": {"move": 1.0},
                            }
                        )
                    }
                }
            ],
            "usage": usage,
        }

    monkeypatch.setattr(lmstudio, "get_json", request)
    replay = run_episode(
        LineWorld(),
        policy(),
        EpisodeConfig(episode_id="safe-usage", seed=7),
        tmp_path / "episode",
    )
    assert replay.result.status == "completed"
    assert (tmp_path / "episode" / "replay.json").is_file()
    json.dumps(replay.model_dump(mode="json"), allow_nan=False)


@pytest.mark.parametrize(
    "response", [None, [], {"choices": [float("nan")]}, {"choices": [{"message": []}]}]
)
def test_malformed_choice_finishes_safe_provider_error_episode(
    tmp_path, monkeypatch, response
):
    from harness_lab_app.gameplay.runner import run_episode

    monkeypatch.setattr(lmstudio, "get_json", lambda *_args: response)
    replay = run_episode(
        LineWorld(),
        policy(),
        EpisodeConfig(episode_id="malformed-choice", seed=7),
        tmp_path / "episode",
    )
    assert replay.result.status == "provider_error"
    assert replay.result.metrics == {}
    assert replay.frames[0].provenance["model_call"] is True
    assert (tmp_path / "episode" / "replay.json").is_file()
    json.dumps(replay.model_dump(mode="json"), allow_nan=False)
