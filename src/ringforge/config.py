"""Configuration IO and deterministic provenance."""

import hashlib
import json
import os
import tempfile
from importlib.resources import files
from pathlib import Path

import yaml

from ringforge.models import ProjectConfig


def default_config() -> ProjectConfig:
    data = {}
    for name in ("process", "geometry", "simulation", "variation"):
        data.update(
            yaml.safe_load(files("ringforge").joinpath(f"defaults/{name}.yaml").read_text("utf-8"))
        )
    return ProjectConfig.model_validate(data)


def config_hash(config: ProjectConfig) -> str:
    raw = json.dumps(config.input_dict(), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def atomic_write(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".pending-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def load_config(path: Path) -> ProjectConfig:
    return ProjectConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
