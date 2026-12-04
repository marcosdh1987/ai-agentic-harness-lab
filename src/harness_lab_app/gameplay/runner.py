"""Bounded observe → decide → validate → step loop, with separate clocks."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from pydantic import ValidationError

from harness_lab_app.gameplay.contracts import (
    Action,
    DecisionFailure,
    EpisodeCancelled,
    Frame,
    Replay,
    ReplayHeader,
)
from harness_lab_app.gameplay.replay import Recorder, observe, summarize

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from pydantic import JsonValue

    from harness_lab_app.gameplay.contracts import (
        DecisionOutcome,
        Environment,
        EpisodeConfig,
        Policy,
    )


def run_episode(
    env: Environment,
    policy: Policy,
    config: EpisodeConfig,
    directory: Path,
    *,
    clock: Callable[[], float] = time.monotonic,
    policy_provenance: dict[str, JsonValue] | None = None,
    wall_deadline: float | None = None,
    cancellation_requested: Callable[[], bool] | None = None,
) -> Replay:
    """Abort invalid decisions; never silently repair, retry or advance time.

    Provider/timeouts are inconclusive (no game metrics). An absolute wall
    deadline uses the supplied clock and retains a labeled partial result.
    Cancellation takes precedence; late responses never advance the simulation.
    Environment/storage failures leave the incremental journal for diagnosis.
    """
    recorder = Recorder(directory)
    env.reset(config.seed)
    initial = current = observe(env, config, 0)
    recorder.append(
        "header",
        ReplayHeader(
            environment_id=env.environment_id,
            environment_version=env.environment_version,
            environment_provenance=getattr(env, "provenance", {}),
            config=config,
            initial=initial,
            policy_provenance=policy_provenance or {},
        ),
    )
    frames: list[Frame] = []
    while not current.terminal and current.tick < config.max_ticks:
        cancelled = cancellation_requested and cancellation_requested()
        started = clock()
        reply = None
        failure_provenance: dict[str, JsonValue] = {}
        outcome: DecisionOutcome = "applied"
        if cancelled:
            outcome = "cancelled"
        elif wall_deadline is not None and started >= wall_deadline:
            outcome = "wall_budget_exhausted"
        timeout = config.decision_timeout_seconds
        if wall_deadline is not None:
            timeout = min(timeout, wall_deadline - started)
        if outcome != "applied":
            latency = 0.0
            failure_provenance = {"model_call": False}
        else:
            try:
                reply = policy(current.model_copy(deep=True), timeout)
            except DecisionFailure as exc:
                outcome = exc.outcome
                failure_provenance = exc.provenance
            except EpisodeCancelled:
                outcome = "cancelled"
                failure_provenance = {"model_call": False}
            except TimeoutError:
                outcome = "timeout"
            except Exception:  # never leak provider credentials into artifacts
                outcome = "provider_error"
            cancelled = cancellation_requested and cancellation_requested()
            finished = clock()
            latency = max(0.0, finished - started)
            if cancelled:
                outcome = "cancelled"
            if outcome != "cancelled":
                if wall_deadline is not None and finished >= wall_deadline:
                    outcome = "wall_budget_exhausted"
                elif latency > config.decision_timeout_seconds:
                    outcome = "timeout"
        action = None
        events: list[str] = []
        ticks = 0
        if outcome == "applied" and reply is not None:
            try:
                action = Action.model_validate_json(reply.action_json)
                action.validate_for(current)
            except (ValidationError, ValueError):
                action = None
                outcome = "invalid_action"
        if action is not None:
            ticks = current.ticks_to_advance
            events = env.step(action.controls, ticks)
            current = observe(env, config, current.tick + ticks)
        frame = Frame(
            action=action,
            observation=current,
            ticks_advanced=ticks,
            events=events,
            latency_seconds=latency,
            outcome=outcome,
            response_text=reply.action_json if reply else None,
            provenance=reply.provenance if reply else failure_provenance,
        )
        frames.append(frame)
        recorder.append("frame", frame)
        if outcome != "applied":
            break
    replay = Replay(
        environment_id=env.environment_id,
        environment_version=env.environment_version,
        environment_provenance=getattr(env, "provenance", {}),
        config=config,
        initial=initial,
        policy_provenance=policy_provenance or {},
        frames=frames,
        result=summarize(config, initial, frames, env),
    )
    recorder.append("result", replay.result)
    recorder.finish(replay)
    return replay
