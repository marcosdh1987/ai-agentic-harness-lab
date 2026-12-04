"""Trusted frame capture and an image-only policy for an already loaded model."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import os
import re
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from harness_lab_app.direct_hosts import get_json
from harness_lab_app.gameplay.contracts import DecisionFailure, PolicyReply
from harness_lab_app.local_tuning.servers import LMStudioServer

if TYPE_CHECKING:
    from harness_lab_app.gameplay.contracts import Observation
    from harness_lab_app.gameplay.lmstudio import LMStudioPolicy

MAX_IMAGE_BYTES = 1024 * 1024
MAX_CAPTURE_RESPONSE = 1500000
SHA256 = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class CapturedFrame:
    image: bytes
    metadata: dict[str, Any]


class CaptureClient:
    """A fixed private endpoint, never a model-supplied URL or executable."""

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")
        parsed = urllib.parse.urlsplit(self.base_url)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Configure an HTTP frame capture service")

    def health(self, timeout: float = 3) -> dict[str, Any]:
        request = urllib.request.Request(self.base_url + "/health")
        with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec B310
            raw = response.read(8193)
        if len(raw) > 8192:
            raise ValueError("Capture health response exceeds limit")
        data = json.loads(raw)
        return self._renderer_metadata(data)

    @staticmethod
    def _renderer_metadata(data: dict) -> dict[str, Any]:
        if (
            not isinstance(data, dict)
            or data.get("width") != 640
            or data.get("height") != 360
            or data.get("camera") != "follow"
            or data.get("hud") is not False
            or not SHA256.fullmatch(str(data.get("renderer_sha256", "")))
        ):
            raise ValueError("Renderer contract mismatch")
        for key in ("renderer_version", "browser_version"):
            if not isinstance(data.get(key), str) or not 1 <= len(data[key]) <= 200:
                raise ValueError("Missing renderer provenance")
        result = {
            key: data[key]
            for key in (
                "width",
                "height",
                "camera",
                "hud",
                "renderer_version",
                "renderer_sha256",
                "browser_version",
            )
        }
        if isinstance(data.get("graphics_backend"), str):
            result["graphics_backend"] = data["graphics_backend"][:500]
        return result

    def capture(self, observation: Observation, timeout: float) -> CapturedFrame:
        pose = {key: observation.state[key] for key in ("x", "z", "heading")}
        if any(
            isinstance(value, bool)
            or not isinstance(value, (float, int))
            or not math.isfinite(value)
            for value in pose.values()
        ):
            raise ValueError("Invalid trusted render pose")
        payload = json.dumps(
            {
                "observation_id": observation.observation_id,
                "tick": observation.tick,
                "pose": pose,
            },
            allow_nan=False,
        ).encode()
        if len(payload) > 8192:
            raise ValueError("Capture request exceeds limit")
        request = urllib.request.Request(
            self.base_url + "/v1/frame",
            data=payload,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec B310
            raw = response.read(MAX_CAPTURE_RESPONSE + 1)
        if len(raw) > MAX_CAPTURE_RESPONSE:
            raise ValueError("Capture response exceeds limit")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("Invalid frame response")
        try:
            image = base64.b64decode(data["image_base64"], validate=True)
        except (KeyError, TypeError, ValueError, binascii.Error) as exc:
            raise ValueError("Invalid frame encoding") from exc
        if (
            len(image) < 33
            or len(image) > MAX_IMAGE_BYTES
            or image[:8] != b"\x89PNG\r\n\x1a\n"
            or image[12:16] != b"IHDR"
            or image[-12:] != b"\0\0\0\0IEND\xaeB`\x82"
            or struct.unpack(">II", image[16:24]) != (640, 360)
        ):
            raise ValueError("Frame must be a bounded 640x360 PNG")
        if (
            data.get("observation_id") != observation.observation_id
            or data.get("tick") != observation.tick
            or data.get("width") != 640
            or data.get("height") != 360
            or data.get("camera") != "follow"
            or data.get("hud") is not False
            or data.get("frame_sha256") != hashlib.sha256(image).hexdigest()
            or not SHA256.fullmatch(str(data.get("renderer_sha256", "")))
        ):
            raise ValueError("Frame identity or renderer contract mismatch")
        for key in ("renderer_version", "browser_version"):
            if not isinstance(data.get(key), str) or not 1 <= len(data[key]) <= 200:
                raise ValueError("Missing renderer provenance")
        capture_seconds = data.get("capture_seconds")
        if (
            isinstance(capture_seconds, bool)
            or not isinstance(capture_seconds, (int, float))
            or not math.isfinite(capture_seconds)
            or capture_seconds < 0
        ):
            raise ValueError("Invalid capture timing")
        metadata = {
            key: data[key]
            for key in (
                "observation_id",
                "tick",
                "frame_sha256",
                "renderer_version",
                "renderer_sha256",
                "browser_version",
                "width",
                "height",
                "camera",
                "hud",
                "capture_seconds",
            )
        }
        if isinstance(data.get("graphics_backend"), str):
            metadata["graphics_backend"] = data["graphics_backend"][:500]
        return CapturedFrame(image, metadata)


class VisionPolicy:
    """Model-visible data is an image and a static action protocol only."""

    def __init__(
        self,
        text_policy: LMStudioPolicy,
        capture_client: CaptureClient,
        directory: Path,
    ):
        self.text_policy = text_policy
        self.capture_client = capture_client
        self.directory = directory
        self.renderer_metadata: dict[str, Any] = {}

    @property
    def provenance(self) -> dict:
        return {
            **self.text_policy.provenance,
            **self.renderer_metadata,
            "observation_mode": "vision",
            "policy_version": "vision-action.v1",
            "frame_contract": {
                "width": 640,
                "height": 360,
                "camera": "follow",
                "hud": False,
            },
        }

    def preflight(self) -> None:
        """Require native advertised vision support without loading any model."""
        try:
            data = get_json(self.text_policy.server.base_url + "/api/v1/models", 3)
            models = data.get("models") or []
            model = next(
                (
                    item
                    for item in models
                    if item.get("key") == self.text_policy.model_id
                ),
                None,
            )
            capabilities = (model or {}).get("capabilities") or {}
            if (
                not isinstance(capabilities, dict)
                or capabilities.get("vision") is not True
            ):
                raise ValueError(
                    "Selected loaded model does not advertise vision support"
                )
            self.renderer_metadata = self.capture_client.health(3)
        except Exception:
            raise ValueError(
                "Vision requires an advertised vision model and a healthy fixed renderer"
            ) from None

    def _archive(self, observation: Observation, frame: CapturedFrame) -> dict:
        digest = hashlib.sha256(observation.observation_id.encode()).hexdigest()
        relative = Path("frames") / f"{observation.tick}-{digest}.png"
        destination = self.directory / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as file:
            file.write(frame.image)
            file.flush()
            os.fsync(file.fileno())
        metadata = {**frame.metadata, "frame_path": relative.as_posix()}
        with (self.directory / "vision.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(metadata, allow_nan=False, sort_keys=True) + "\n")
            file.flush()
            os.fsync(file.fileno())
        return metadata

    def _check_model_identity(self, timeout: float) -> None:
        """Discover only; never let an unloaded/replaced instance auto-load."""
        if timeout <= 0:
            raise TimeoutError("Decision budget exhausted")
        server = LMStudioServer(
            self.text_policy.server.base_url, timeout=min(timeout, 3)
        )
        model = next(
            (
                model
                for model in server.list_models()
                if model.id == self.text_policy.model_id
            ),
            None,
        )
        if model is None or not model.loaded or not model.instance_ids:
            raise ValueError("Frozen model instance is no longer loaded")
        served = model.served.model_dump(mode="json") if model.served else {}
        facts = {
            "quantization": model.quantization,
            "arch": model.arch,
            "size_bytes": model.size_bytes,
            "max_context": model.max_context,
        }
        if (
            model.instance_ids[0] != self.text_policy.instance_id
            or served != self.text_policy.served_config
            or facts != self.text_policy.model_facts
        ):
            raise ValueError("Frozen model identity or serving configuration changed")

    def __call__(self, observation: Observation, timeout: float) -> PolicyReply:
        started = time.monotonic()
        provenance = {
            **self.provenance,
            "model_call": False,
            "inference_seconds": 0.0,
            "capture_seconds": 0.0,
        }
        stage = "model_identity"
        try:
            identity_started = time.monotonic()
            try:
                self._check_model_identity(timeout)
            finally:
                provenance["identity_check_seconds"] = (
                    time.monotonic() - identity_started
                )
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                raise TimeoutError("Model discovery exhausted decision budget")
            stage = "capture"
            capture_started = time.monotonic()
            try:
                frame = self.capture_client.capture(observation, remaining)
            finally:
                provenance["capture_seconds"] = time.monotonic() - capture_started
            if self.renderer_metadata and any(
                frame.metadata.get(key) != value
                for key, value in self.renderer_metadata.items()
            ):
                raise ValueError("Renderer changed after preflight")
            provenance.update(self._archive(observation, frame))
            provenance["capture_seconds"] = time.monotonic() - capture_started
            remaining = timeout - (time.monotonic() - started)
            if remaining <= 0:
                raise TimeoutError("Capture exhausted decision budget")
            protocol = {
                "observation_id": observation.observation_id,
                "ticks_per_action": observation.ticks_to_advance,
                "tick_rate": observation.tick_rate,
                "controls": {
                    name: {"minimum": bound.minimum, "maximum": bound.maximum}
                    for name, bound in observation.controls.items()
                },
            }
            prompt = (
                "Drive the red car around the visible road and finish one lap through "
                "the ordered checkpoints. Use only the image. Throttle accelerates, "
                "brake slows, steer -1 turns left and +1 turns right; reset=1 recovers "
                "at the last checkpoint with a time penalty. Controls are held for "
                "the advertised ticks. Simulation pauses during inference. Return "
                "only the JSON action with version gameplay.v1, observation_id and "
                "every advertised control.\nPROTOCOL\n" + json.dumps(protocol)
            )
            control_schema = {
                name: {
                    "type": "integer" if bound.integer else "number",
                    "minimum": bound.minimum,
                    "maximum": bound.maximum,
                }
                for name, bound in observation.controls.items()
            }
            schema = {
                "type": "object",
                "properties": {
                    "version": {"type": "string", "const": "gameplay.v1"},
                    "observation_id": {
                        "type": "string",
                        "const": observation.observation_id,
                    },
                    "controls": {
                        "type": "object",
                        "properties": control_schema,
                        "required": list(control_schema),
                        "additionalProperties": False,
                    },
                },
                "required": ["version", "observation_id", "controls"],
                "additionalProperties": False,
            }
            payload = {
                "model": self.text_policy.instance_id,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": "data:image/png;base64,"
                                    + base64.b64encode(frame.image).decode()
                                },
                            },
                        ],
                    }
                ],
                "max_tokens": 512,
                "temperature": 0,
                "reasoning_effort": "none",
                "stream": False,
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "game_action",
                        "strict": True,
                        "schema": schema,
                    },
                },
            }
            provenance["request_sha256"] = hashlib.sha256(
                json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            stage = "inference"
            provenance["model_call"] = True
            inference_started = time.monotonic()
            try:
                response = get_json(
                    self.text_policy.server.base_url + "/v1/chat/completions",
                    remaining,
                    payload,
                )
            finally:
                provenance["inference_seconds"] = time.monotonic() - inference_started
            if response.get("error") or not response.get("choices"):
                raise ValueError("Vision completion failed")
            choice = response["choices"][0]
            content = choice.get("message", {}).get("content")
            if not isinstance(content, str):
                raise ValueError("Vision completion has no action")
            usage = response.get("usage") or {}
            provenance.update(
                {
                    "prompt_tokens": usage.get("prompt_tokens"),
                    "completion_tokens": usage.get("completion_tokens"),
                    "finish_reason": choice.get("finish_reason"),
                    "response_model": response.get("model"),
                }
            )
            return PolicyReply(action_json=content, provenance=provenance)
        except Exception as exc:
            provenance["failure_stage"] = stage
            timed_out = any(
                isinstance(error, TimeoutError)
                or isinstance(getattr(error, "reason", None), TimeoutError)
                for error in (exc, exc.__cause__)
            )
            raise DecisionFailure(
                "Vision decision failed",
                outcome="timeout" if timed_out else "provider_error",
                provenance=provenance,
            ) from None
