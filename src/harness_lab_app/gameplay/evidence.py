"""Bounded evidence reads; recorded metadata never grants arbitrary path access."""

from __future__ import annotations

import hashlib
import re
import struct
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

from harness_lab_app.gameplay.contracts import Replay

MAX_REPLAY_BYTES = 32 * 1024 * 1024
MAX_IMAGE_BYTES = 1024 * 1024
FRAME_PATH = re.compile(r"frames/[0-9]+-[0-9a-f]{64}\.png")


class EvidenceLimitExceeded(ValueError):
    """A recording exceeds a caller's bounded read budget."""


@dataclass
class ReadBudget:
    """Charge actual bytes before parsing, including rejected/corrupt evidence."""

    maximum: int
    consumed: int = 0

    @property
    def remaining(self) -> int:
        return max(0, self.maximum - self.consumed)

    def charge(self, size: int) -> None:
        self.consumed += size
        if self.consumed > self.maximum:
            raise EvidenceLimitExceeded(
                "Recording evidence exceeds the shared read limit"
            )


def _bounded(path: Path, maximum: int, budget: ReadBudget | None = None) -> bytes:
    if budget is not None:
        maximum = min(maximum, budget.remaining)
    if not path.is_file():
        raise LookupError("Recording evidence is not finalized or unavailable")
    if path.stat().st_size > maximum:
        raise EvidenceLimitExceeded("Recording evidence exceeds the read limit")
    with path.open("rb") as file:
        data = file.read(maximum + 1)
    if budget is not None:
        budget.charge(len(data))
    if len(data) > maximum:
        raise EvidenceLimitExceeded("Recording evidence exceeds the read limit")
    return data


def read_recording_with_size(
    path: Path,
    episode_id: str,
    *,
    max_bytes: int | None = None,
    budget: ReadBudget | None = None,
) -> tuple[Replay, int]:
    limit = MAX_REPLAY_BYTES if max_bytes is None else min(MAX_REPLAY_BYTES, max_bytes)
    payload = _bounded(path, limit, budget)
    replay = Replay.model_validate_json(payload)
    if replay.config.episode_id != episode_id:
        raise ValueError("Recording identity mismatch")
    if len(replay.frames) > replay.config.max_ticks + 1:
        raise ValueError("Recording frame count exceeds the limit")
    return replay, len(payload)


def read_recording(path: Path, episode_id: str) -> Replay:
    return read_recording_with_size(path, episode_id)[0]


def read_frame(path: Path, replay: Replay, index: int) -> bytes:
    if not 0 <= index < len(replay.frames):
        raise LookupError("Decision image not found")
    metadata = replay.frames[index].provenance
    relative = metadata.get("frame_path")
    if relative is None:
        raise LookupError("This decision has no archived image")
    if not isinstance(relative, str) or not FRAME_PATH.fullmatch(relative):
        raise ValueError("Invalid archived image path")
    directory = path.parent.resolve()
    candidate = directory / relative
    if (
        candidate.is_symlink()
        or candidate.parent.is_symlink()
        or not candidate.resolve().is_relative_to(directory)
    ):
        raise ValueError("Invalid archived image path")
    image = _bounded(candidate, MAX_IMAGE_BYTES)
    if (
        len(image) < 33
        or image[:8] != b"\x89PNG\r\n\x1a\n"
        or image[12:16] != b"IHDR"
        or struct.unpack(">II", image[16:24]) != (640, 360)
        or image[-12:] != b"\0\0\0\0IEND\xaeB`\x82"
    ):
        raise ValueError("Archived image is not the expected PNG")
    if hashlib.sha256(image).hexdigest() != metadata.get("frame_sha256"):
        raise ValueError("Archived image hash mismatch")
    return image
