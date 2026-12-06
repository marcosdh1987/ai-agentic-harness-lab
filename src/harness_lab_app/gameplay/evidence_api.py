"""Session-protected read-only projections of finalized racing evidence."""

import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlmodel import Session

from harness_lab_app.db import get_session
from harness_lab_app.gameplay.analysis import analyze_replay, decisions_csv
from harness_lab_app.gameplay.cohort import summarize_cohort
from harness_lab_app.gameplay.comparison import ComparisonStore
from harness_lab_app.gameplay.evidence import (
    EvidenceLimitExceeded,
    ReadBudget,
    read_frame,
    read_recording,
    read_recording_with_size,
)
from harness_lab_app.gameplay.execution import load_execution
from harness_lab_app.gameplay.racing_service import RacingService
from harness_lab_app.gameplay.replay import canonical

SessionDep = Annotated[Session, Depends(get_session)]
router = APIRouter(prefix="/api/gameplay/racing")

MAX_COHORT_BYTES = 16 * 1024 * 1024
RecordingID = Annotated[
    str, StringConstraints(pattern=r"^(?:race|compare)-[0-9a-f]{20}$")
]


class CohortSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    episode_ids: list[RecordingID] = Field(min_length=1, max_length=16)

    @field_validator("episode_ids")
    @classmethod
    def distinct(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("Choose distinct recordings")
        return values


@router.post("/comparisons/analysis")
def cohort_analysis(selection: CohortSelection):
    analyses = []
    unavailable = []
    budget = ReadBudget(MAX_COHORT_BYTES)
    store = ComparisonStore()
    for ident in selection.episode_ids:
        try:
            path = store.path(ident)
            replay, _ = read_recording_with_size(path, ident, budget=budget)
            data = analyze_replay(replay)
            attach_execution(data, path, replay)
            analyses.append(data)
        except EvidenceLimitExceeded as exc:
            raise HTTPException(
                413,
                "Selection exceeds the aggregate replay read limit; choose fewer recordings.",
            ) from exc
        except LookupError:
            unavailable.append({"episode_id": ident, "code": "missing_recording"})
        except ValueError:
            unavailable.append({"episode_id": ident, "code": "invalid_recording"})
        except OSError:
            unavailable.append({"episode_id": ident, "code": "recording_read_error"})
    result = summarize_cohort(analyses)
    result["excluded"].extend(unavailable)
    result["selection"].update(
        episode_count=len(selection.episode_ids),
        requested_episode_count=len(selection.episode_ids),
        finalized_episode_count=len(analyses),
        excluded_episode_count=len(result["excluded"]),
        replay_bytes_read=budget.consumed,
    )
    result["sources"] = {data["episode_id"]: data["source"] for data in analyses}
    return JSONResponse(
        result,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


def episode_path(episode_id: str, session: SessionDep) -> Path:
    service = RacingService(session)
    try:
        row = service.get(episode_id)
    except LookupError as exc:
        raise HTTPException(404, "Race episode not found") from exc
    return service.runs_dir / row.episode_id / "gameplay" / "replay.json"


def comparison_path(episode_id: str) -> Path:
    from harness_lab_app.gameplay.bundled_recordings import ensure_bundled_recordings

    store = ComparisonStore()
    try:
        path = store.path(episode_id)
        if not path.is_file():
            ensure_bundled_recordings(store)
        return path
    except LookupError as exc:
        raise HTTPException(404, "Comparison recording not found") from exc
    except (ValueError, OSError, RuntimeError) as exc:
        raise HTTPException(503, "Recording evidence is unavailable") from exc


def attach_execution(data: dict, path: Path, replay) -> None:
    """Optional operational evidence must not hide a readable simulation trace."""
    try:
        timing = load_execution(path.with_name("execution.json"), replay)
    except (ValueError, OSError):
        data["execution"] = {
            "status": "invalid",
            "warning": "Supplementary execution evidence is unreadable or inconsistent; replay evidence remains available.",
        }
        return
    if timing is None:
        return
    if timing.execution_seconds + 1e-6 < data["timing"]["recorded_decision_seconds"]:
        data["execution"] = {
            "status": "invalid",
            "warning": "Worker duration is shorter than its recorded decisions; supplementary timing is excluded.",
        }
        return
    metadata = timing.model_dump(mode="json")
    data["execution"] = {**metadata, "status": "recorded"}
    data["source"]["execution_sha256"] = hashlib.sha256(
        canonical(metadata).encode()
    ).hexdigest()
    data["timing"]["worker_execution_seconds"] = timing.execution_seconds
    data["timing"]["queue_seconds"] = timing.queue_seconds


def _serve(path: Path, episode_id: str, kind: str, index: int = 0):
    try:
        replay = read_recording(path, episode_id)
        headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
        if kind == "image":
            return Response(
                read_frame(path, replay, index), media_type="image/png", headers=headers
            )
        data = analyze_replay(replay)
        attach_execution(data, path, replay)
        if kind == "csv":
            headers["Content-Disposition"] = (
                f'attachment; filename="{episode_id}-decisions.csv"'
            )
            return Response(decisions_csv(data), media_type="text/csv", headers=headers)
        return JSONResponse(data, headers=headers)
    except LookupError as exc:
        raise HTTPException(
            404, "Recording or decision evidence is unavailable"
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            422, "Recording evidence is corrupt, inconsistent or exceeds the read limit"
        ) from exc
    except OSError as exc:
        raise HTTPException(503, "Recording evidence cannot be read") from exc


def _install(prefix: str, resolver: Callable[..., Path]) -> None:
    @router.get(prefix + "/{episode_id}/analysis")
    def analysis(episode_id: str, path: Path = Depends(resolver)):
        return _serve(path, episode_id, "analysis")

    @router.get(prefix + "/{episode_id}/analysis.csv")
    def csv_export(episode_id: str, path: Path = Depends(resolver)):
        return _serve(path, episode_id, "csv")

    @router.get(prefix + "/{episode_id}/frames/{index}.png")
    def frame(episode_id: str, index: int, path: Path = Depends(resolver)):
        return _serve(path, episode_id, "image", index)


_install("/episodes", episode_path)
_install("/comparisons/episodes", comparison_path)
