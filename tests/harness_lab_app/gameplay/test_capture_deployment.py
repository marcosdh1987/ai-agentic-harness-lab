"""Capture isolation stays optional and its temporary mount stays valid YAML."""

from pathlib import Path

import pytest
import yaml


@pytest.mark.parametrize(
    "name", ["docker-compose.yml", "deploy/compose.racing-studio.yml"]
)
def test_capture_container_remains_private_and_bounded(name):
    root = Path(__file__).resolve().parents[3]
    capture = yaml.safe_load((root / name).read_text())["services"]["capture"]
    assert capture["profiles"] == ["vision"]
    assert not capture.get("ports")
    assert capture["read_only"] is True
    assert "ALL" in capture["cap_drop"]
    assert capture["mem_limit"] == "512m"
    assert capture["cpus"] == 1.0
    assert capture["pids_limit"] <= 192
    mounts = capture["tmpfs"]
    # This checks a container mount declaration, not a host temporary file.
    assert len(mounts) == 1 and mounts[0].startswith("/tmp:")  # nosec B108
    assert "size=256m" in mounts[0] and "nosuid" in mounts[0]
