"""Bounded, verified demo checkpoints installed without replacing operator evidence."""

from __future__ import annotations

import errno
import gzip
import hashlib
import io
import json
import math
import os
import re
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from harness_lab_app.config import get_settings
from harness_lab_app.gameplay.comparison import CONDITION, BenchmarkEnvironment
from harness_lab_app.gameplay.contracts import Replay
from harness_lab_app.gameplay.racing import RacingEnvironment
from harness_lab_app.gameplay.replay import verify_replay

if TYPE_CHECKING:
    from pydantic import JsonValue

    from harness_lab_app.gameplay.comparison import ComparisonStore
    from harness_lab_app.gameplay.contracts import ControlBounds, Environment

MAX_COMPRESSED = 256 * 1024
MAX_EXPANDED = 3 * 1024 * 1024


def _same_precision(actual: object, recorded: object) -> bool:
    """Permit only finite float roundoff; retain exact keys, integers and structure."""
    if type(actual) is not type(recorded):
        return False
    if isinstance(actual, float) and isinstance(recorded, float):
        return math.isfinite(actual) and abs(actual - recorded) <= 1e-9
    if isinstance(actual, dict) and isinstance(recorded, dict):
        return actual.keys() == recorded.keys() and all(
            _same_precision(value, recorded[key]) for key, value in actual.items()
        )
    if isinstance(actual, list) and isinstance(recorded, list):
        return len(actual) == len(recorded) and all(
            _same_precision(a, r) for a, r in zip(actual, recorded, strict=True)
        )
    return actual == recorded


class _RecordedPrecisionEnvironment:
    """Verify real physics before retaining shipped precision for observation hashes.

    Native Node builds can differ in their last floating point bits. This adapter
    is restricted to bundled checkpoints; ordinary replay verification stays exact.
    """

    def __init__(self, environment: Environment, replay: Replay):
        self.environment = environment
        self.environment_id = environment.environment_id
        self.environment_version = environment.environment_version
        self.instructions = environment.instructions
        self.provenance = getattr(environment, "provenance", {})
        self.states = iter(
            [replay.initial.state]
            + [
                frame.observation.state
                for frame in replay.frames
                if frame.outcome == "applied"
            ]
        )
        self.recorded_metrics = replay.result.metrics

    def reset(self, seed: int) -> None:
        self.environment.reset(seed)

    def state(self) -> dict[str, JsonValue]:
        recorded = next(self.states)
        if not _same_precision(self.environment.state(), recorded):
            raise ValueError("Bundled replay state exceeds floating point tolerance")
        return recorded

    def controls(self) -> dict[str, ControlBounds]:
        return self.environment.controls()

    def step(self, controls: dict[str, float], ticks: int) -> list[str]:
        return self.environment.step(controls, ticks)

    def terminal(self) -> bool:
        return self.environment.terminal()

    def metrics(self) -> dict[str, float]:
        actual = {
            key: float(value) for key, value in self.environment.metrics().items()
        }
        if not _same_precision(actual, self.recorded_metrics):
            raise ValueError("Bundled replay metrics exceed floating point tolerance")
        return self.recorded_metrics


@lru_cache(maxsize=2)
def _verified(source: bytes, engine: str, core_engine: str) -> tuple[Replay, ...]:
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(source)) as stream:
            raw = stream.read(MAX_EXPANDED + 1)
        if len(raw) > MAX_EXPANDED:
            raise ValueError("Bundled recordings exceed expanded size limit")
        document = json.loads(raw)
        if (
            set(document) != {"version", "recordings"}
            or document["version"] != "racing-demo.v1"
        ):
            raise ValueError("Unsupported bundled recordings version")
        items = document["recordings"]
        if not isinstance(items, list) or not 1 <= len(items) <= 8:
            raise ValueError("Supply one to eight bundled recordings")
        replays = tuple(Replay.model_validate(item) for item in items)
        ids = set()
        for replay in replays:
            config = replay.config
            if (
                not re.fullmatch(r"(?:compare|race)-[a-f0-9]{20}", config.episode_id)
                or config.episode_id in ids
            ):
                raise ValueError("Unsafe or duplicate bundled recording identity")
            ids.add(config.episode_id)
            if (
                replay.environment_id,
                replay.environment_version,
                config.seed,
                config.tick_rate,
                config.ticks_per_action,
                config.max_ticks,
            ) not in (
                ("tidal-ring-data-v1", "1", 7, 60, 30, 3780),
                ("tidal-ring", "1", 7, 60, 12, 7200),
                ("tidal-ring", "1", 7, 60, 1, 7200),
            ):
                raise ValueError("Bundled recording condition mismatch")
            if config.ticks_per_action == 1 and any(
                replay.policy_provenance.get(key) != value
                for key, value in {
                    "controller": "human-recorded-controls",
                    "input_profile": "responsive",
                    "policy_version": "human-keyboard.v1",
                    "steering_sensitivity": 3,
                    "steering_gravity": 3,
                    "steering_snap": True,
                    "input_cadence_hz": 60,
                }.items()
            ):
                raise ValueError("Bundled responsive recording provenance mismatch")
            expected_engine = (
                engine if replay.environment_id == "tidal-ring-data-v1" else core_engine
            )
            if replay.environment_provenance.get("engine_sha256") != expected_engine:
                raise ValueError("Bundled recording executable fingerprint mismatch")
        with tempfile.TemporaryDirectory(prefix="racing-checkpoints-") as directory:
            path = Path(directory) / "replay.json"
            for replay in replays:
                path.write_text(replay.model_dump_json())
                env_type = (
                    BenchmarkEnvironment
                    if replay.environment_id == "tidal-ring-data-v1"
                    else RacingEnvironment
                )
                with env_type() as env:
                    verify_replay(path, _RecordedPrecisionEnvironment(env, replay))
        return replays
    except (OSError, EOFError, TypeError, KeyError) as exc:
        raise ValueError("Invalid bundled recordings pack") from exc


def ensure_bundled_recordings(
    store: ComparisonStore, pack_path: Path | None = None
) -> tuple[Replay, ...]:
    """Seed missing demos once verified; retain conflicting or interrupted evidence."""
    source = (
        pack_path
        or get_settings().repo_root
        / "benchmarks/racing-recordings-v1/checkpoints.json.gz"
    )
    if not source.exists():
        return ()
    with source.open("rb") as stream:
        compressed = stream.read(MAX_COMPRESSED + 1)
    if len(compressed) > MAX_COMPRESSED:
        raise ValueError("Bundled recordings exceed compressed size limit")
    root = Path(__file__).resolve().parents[3]
    engine = hashlib.sha256(
        (root / "frontend/src/gameplay/racingBenchmark.mjs").read_bytes()
        + (root / "frontend/src/gameplay/racing.mjs").read_bytes()
    ).hexdigest()
    core_engine = hashlib.sha256(
        (root / "frontend/src/gameplay/racing.mjs").read_bytes()
    ).hexdigest()
    replays = _verified(compressed, engine, core_engine)
    available = []
    for replay in replays:
        path = store.path(replay.config.episode_id)
        if path.parent.exists():
            if path.is_file() and path.read_text() == replay.model_dump_json():
                available.append(replay)
            continue
        path.parent.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            dir=path.parent.parent, prefix=".bundled-"
        ) as temporary:
            staged = Path(temporary)
            (staged / "replay.json").write_text(replay.model_dump_json())
            try:
                os.rename(staged, path.parent)
            except OSError as exc:
                if (
                    exc.errno not in (errno.EEXIST, errno.ENOTEMPTY)
                    or not path.parent.exists()
                ):
                    raise
                continue
        available.append(replay)
    return tuple(available)


def default_comparison(store: ComparisonStore) -> dict | None:
    """Return a virtual demo selection only for a studio with no saved session."""
    if (store.root / "current.json").exists() or (
        store.root / "selection.json"
    ).exists():
        return None
    replays = ensure_bundled_recordings(store)
    if not replays:
        return None
    from harness_lab_app.gameplay.recordings import describe

    conditions = {
        (
            r.environment_id,
            r.config.ticks_per_action,
            r.config.max_ticks,
            r.environment_provenance["engine_sha256"],
        )
        for r in replays
    }
    return {
        "mixed_recording_rules": len(conditions) > 1,
        "condition": {
            **CONDITION,
            "environment_id": replays[0].environment_id,
            "environment_version": replays[0].environment_version,
            "ticks_per_action": replays[0].config.ticks_per_action,
            "max_ticks": replays[0].config.max_ticks,
            "engine_sha256": replays[0].environment_provenance["engine_sha256"],
        },
        "competitors": [describe(replay) for replay in replays],
        "state": "completed",
        "session_id": "bundled-racing-demo-v1",
    }
