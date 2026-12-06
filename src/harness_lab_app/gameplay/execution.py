"""Optional worker timing evidence, linked to an immutable canonical replay."""

from __future__ import annotations

import hashlib
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from harness_lab_app.gameplay.replay import canonical

if TYPE_CHECKING:
    from harness_lab_app.gameplay.contracts import Replay

MAX_EXECUTION_BYTES = 16 * 1024
ClockIssue = Literal["created_after_worker_start", "finished_before_worker_start"]


class ExecutionTiming(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)

    schema_version: Literal["racing-execution.v1"]
    episode_id: str = Field(min_length=1, max_length=100)
    canonical_replay_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    execution_seconds: float = Field(ge=0)
    started_at: datetime
    finished_at: datetime
    queue_seconds: float | None = Field(ge=0)
    clock_issues: list[ClockIssue] = Field(default_factory=list, max_length=2)

    @model_validator(mode="after")
    def consistent_clocks(self) -> ExecutionTiming:
        for stamp in (self.started_at, self.finished_at):
            if stamp.utcoffset() != UTC.utcoffset(stamp):
                raise ValueError("Execution timestamps require UTC")
        if len(set(self.clock_issues)) != len(self.clock_issues):
            raise ValueError("Duplicate clock issue")
        if (self.queue_seconds is None) != (
            "created_after_worker_start" in self.clock_issues
        ):
            raise ValueError("Missing queue duration requires a clock issue")
        if (self.finished_at < self.started_at) != (
            "finished_before_worker_start" in self.clock_issues
        ):
            raise ValueError("Wallclock reversal requires a clock issue")
        return self


def _replay_sha256(replay: Replay) -> str:
    return hashlib.sha256(
        canonical(replay.model_dump(mode="json")).encode()
    ).hexdigest()


def write_execution(
    path: Path,
    replay: Replay,
    *,
    started_at: datetime,
    finished_at: datetime,
    created_at: datetime,
    execution_seconds: float,
) -> None:
    """Fsync and atomically publish once; a failed write never truncates evidence.

    Only database creation timestamps may be naive: SQLite stores UTC without
    timezone information. Execution duration is monotonic and independent of
    the reported wall timestamps. Queue duration uses wall clocks only.
    """
    created = (
        created_at.replace(tzinfo=UTC)
        if created_at.tzinfo is None
        else created_at.astimezone(UTC)
    )
    queue = (started_at - created).total_seconds()
    issues: list[ClockIssue] = []
    if queue < 0:
        issues.append("created_after_worker_start")
    if finished_at < started_at:
        issues.append("finished_before_worker_start")
    timing = ExecutionTiming(
        schema_version="racing-execution.v1",
        episode_id=replay.config.episode_id,
        canonical_replay_sha256=_replay_sha256(replay),
        started_at=started_at,
        finished_at=finished_at,
        execution_seconds=execution_seconds,
        queue_seconds=queue if queue >= 0 else None,
        clock_issues=issues,
    )
    payload = (canonical(timing.model_dump(mode="json")) + "\n").encode()
    if len(payload) > MAX_EXECUTION_BYTES:
        raise ValueError("Execution artifact exceeds size limit")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, suffix=".tmp", delete=False
        ) as file:
            temporary = Path(file.name)
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        # link is atomic and refuses an existing destination, unlike replace.
        os.link(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def load_execution(path: Path, replay: Replay) -> ExecutionTiming | None:
    """Read bounded, strict evidence; legacy absence is unknown, corruption fails."""
    try:
        with path.open("rb") as file:
            payload = file.read(MAX_EXECUTION_BYTES + 1)
    except FileNotFoundError:
        return None
    if len(payload) > MAX_EXECUTION_BYTES:
        raise ValueError("Execution artifact exceeds size limit")
    timing = ExecutionTiming.model_validate_json(payload)
    if timing.episode_id != replay.config.episode_id:
        raise ValueError("Execution episode identity differs from replay")
    if timing.canonical_replay_sha256 != _replay_sha256(replay):
        raise ValueError("Execution artifact belongs to a different replay")
    return timing
