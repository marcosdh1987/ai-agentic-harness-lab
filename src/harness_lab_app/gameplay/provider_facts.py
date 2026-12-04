"""Validate response shape and keep optional provider facts safe for journals."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pydantic import JsonValue


def _count(value: object) -> int | None:
    # bool is an int subclass; floats/strings are never reported token counts.
    return value if type(value) is int and value >= 0 else None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and 0 < len(value) <= 200 else None


def completion_evidence(response: object) -> tuple[str, dict[str, JsonValue]]:
    """Reject malformed actions; ignore invalid optional metadata, never coerce it.

    Python's JSON decoder accepts NaN and Infinity. Copying an arbitrary usage
    value into provenance can therefore destroy both the reply and the failure
    frame. Only whitelisted, bounded strings and exact nonnegative counts leave
    this boundary; absent or invalid optional facts stay null.
    """
    if not isinstance(response, dict) or response.get("error"):
        raise ValueError("Provider completion failed")
    choices = response.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ValueError("Provider completion has no choice")
    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("content"), str):
        raise ValueError("Provider completion has no action")
    usage = response.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    details = usage.get("completion_tokens_details")
    details = details if isinstance(details, dict) else {}
    facts: dict[str, JsonValue] = {
        "prompt_tokens": _count(usage.get("prompt_tokens")),
        "completion_tokens": _count(usage.get("completion_tokens")),
        "reasoning_tokens": _count(details.get("reasoning_tokens")),
        "finish_reason": _text(choice.get("finish_reason")),
        "response_model": _text(response.get("model")),
    }
    return message["content"], facts
