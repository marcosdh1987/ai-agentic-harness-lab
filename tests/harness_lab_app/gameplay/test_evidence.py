"""Evidence access is bounded and cannot turn replay paths into file access."""

import hashlib
import struct

import pytest

from harness_lab_app.gameplay.contracts import Action, EpisodeConfig, PolicyReply
from harness_lab_app.gameplay.evidence import read_frame, read_recording
from harness_lab_app.gameplay.fixture import LineWorld
from harness_lab_app.gameplay.runner import run_episode


def recorded(tmp_path):
    def policy(observation, timeout):
        return PolicyReply(
            action_json=Action(
                observation_id=observation.observation_id, controls={"move": 1.0}
            ).model_dump_json()
        )

    return run_episode(
        LineWorld(),
        policy,
        EpisodeConfig(episode_id="evidence-test", seed=7),
        tmp_path / "episode",
    )


def image():
    return (
        b"\x89PNG\r\n\x1a\n"
        + b"\0\0\0\rIHDR"
        + struct.pack(">II", 640, 360)
        + b"\x08\x02\0\0\0"
        + b"\0\0\0\0IEND\xaeB`\x82"
    )


def test_recording_identity_and_bounded_read(tmp_path, monkeypatch):
    replay = recorded(tmp_path)
    path = tmp_path / "episode" / "replay.json"
    assert read_recording(path, replay.config.episode_id) == replay
    with pytest.raises(ValueError, match="identity"):
        read_recording(path, "another")
    monkeypatch.setattr("harness_lab_app.gameplay.evidence.MAX_REPLAY_BYTES", 16)
    with pytest.raises(ValueError, match="limit"):
        read_recording(path, replay.config.episode_id)


def with_frame(tmp_path):
    replay = recorded(tmp_path)
    png = image()
    relative = "frames/0-" + "a" * 64 + ".png"
    path = tmp_path / "episode" / relative
    path.parent.mkdir()
    path.write_bytes(png)
    replay.frames[0].provenance.update(
        frame_path=relative, frame_sha256=hashlib.sha256(png).hexdigest()
    )
    return replay, path, png


def test_archived_frame_is_hash_verified(tmp_path):
    replay, path, png = with_frame(tmp_path)
    assert read_frame(path.parent.parent / "replay.json", replay, 0) == png
    path.write_bytes(png + b"changed")
    with pytest.raises(ValueError, match=r"hash|PNG"):
        read_frame(path.parent.parent / "replay.json", replay, 0)


@pytest.mark.parametrize(
    "relative",
    [
        "../../secret.png",
        "/secret.png",
        "frames/../../secret.png",
        "frames/not-a-frame.png",
    ],
)
def test_frame_metadata_is_not_an_arbitrary_path(tmp_path, relative):
    replay, path, _ = with_frame(tmp_path)
    replay.frames[0].provenance["frame_path"] = relative
    with pytest.raises(ValueError, match="path"):
        read_frame(path.parent.parent / "replay.json", replay, 0)


def test_frame_symlink_cannot_escape_episode(tmp_path):
    replay, path, png = with_frame(tmp_path)
    outside = tmp_path / "outside.png"
    outside.write_bytes(png)
    path.unlink()
    path.symlink_to(outside)
    with pytest.raises(ValueError, match="path"):
        read_frame(path.parent.parent / "replay.json", replay, 0)


def test_missing_frame_index_is_not_a_file_lookup(tmp_path):
    replay, path, _ = with_frame(tmp_path)
    for index in (-1, 1000):
        with pytest.raises(LookupError):
            read_frame(path.parent.parent / "replay.json", replay, index)
