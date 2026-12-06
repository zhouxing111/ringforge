"""Workspace-scoped configuration and immutable design snapshots."""

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import yaml

from ringforge import __version__
from ringforge.config import atomic_write, config_hash, default_config, load_config
from ringforge.geometry import apply_process_bias, generate_geometry
from ringforge.models import ProjectConfig


class ConflictError(ValueError):
    pass


class ProjectStore:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.state = self.root / ".ringforge"
        self.config_path = self.state / "project.yaml"
        self.lock = threading.RLock()

    def current(self) -> ProjectConfig:
        return load_config(self.config_path) if self.config_path.exists() else default_config()

    def save(self, config: ProjectConfig, revision: str):
        generate_geometry(apply_process_bias(config).geometry)
        with self.lock:
            if revision != config_hash(self.current()):
                raise ConflictError("配置已被其他窗口修改，请刷新后再保存")
            atomic_write(
                self.config_path,
                yaml.safe_dump(config.input_dict(), allow_unicode=True, sort_keys=False),
            )

    @contextmanager
    def connect(self):
        self.state.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.state / "registry.sqlite")
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS designs (
            id TEXT PRIMARY KEY, created_at TEXT NOT NULL, software_version TEXT NOT NULL,
            config_json TEXT NOT NULL, geometry_json TEXT NOT NULL)""")
        try:
            with db:
                yield db
        finally:
            db.close()

    def snapshot(self, config: ProjectConfig) -> str:
        geometry = generate_geometry(apply_process_bias(config).geometry)
        design_id = "D-" + config_hash(config)[:16]
        with self.connect() as db:
            db.execute(
                "INSERT OR IGNORE INTO designs VALUES (?, ?, ?, ?, ?)",
                (
                    design_id,
                    datetime.now(timezone.utc).isoformat(),
                    __version__,
                    json.dumps(config.input_dict()),
                    json.dumps(geometry, allow_nan=False),
                ),
            )
        return design_id

    def designs(self) -> list[dict]:
        if not (self.state / "registry.sqlite").exists():
            return []
        with self.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id, created_at, software_version FROM designs ORDER BY created_at DESC"
                )
            ]

    def design(self, design_id: str) -> dict | None:
        with self.connect() as db:
            row = db.execute("SELECT * FROM designs WHERE id = ?", (design_id,)).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"],
            "created_at": row["created_at"],
            "software_version": row["software_version"],
            "config": json.loads(row["config_json"]),
            "geometry": json.loads(row["geometry_json"]),
        }
