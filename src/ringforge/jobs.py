"""Durable, immutable inputs and explicit states for one workstation queue."""

import json
import sqlite3
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import Field

from ringforge import __version__
from ringforge.config import atomic_write, config_hash
from ringforge.exports import geometry_bundle
from ringforge.models import Model, ProcessConfig, ProjectConfig

ACTIVE = ("preparing", "running", "exporting")


class StationSettings(Model):
    python_executable: str = (
        str(Path(sys.executable).with_name("python.exe"))
        if sys.executable.lower().endswith("pythonw.exe")
        else sys.executable
    )
    lumapi_directory: str = ""
    template_fsp: str = ""
    geometry_group: str = Field(default="ringforge_geometry", pattern=r"^[A-Za-z][A-Za-z0-9_]*$")
    solver_name: str = "FDTD"
    source_name: str = "source"
    through_monitor: str = "through"
    drop_monitor: str = "drop"
    box_name: str = "BOX"
    cladding_name: str = "cladding"
    mesh_name: str = ""
    through_sign: Literal[-1, 1] = 1
    drop_sign: Literal[-1, 1] = -1
    port_offset_um: float = Field(default=1.5, gt=0, le=100)
    pml_buffer_um: float = Field(default=1, gt=0, le=100)
    transverse_margin_um: float = Field(default=2, gt=0, le=100)
    template_confirmed: bool = False
    process_reference: dict | None = None
    preview_project: dict | None = None

    def check(self):
        if not Path(self.python_executable).is_file():
            raise ValueError("Python 解释器路径无效")
        if Path(self.python_executable).name.lower() == "pythonw.exe":
            raise ValueError("工作进程请选择 python.exe，以便可靠传输命令和日志")
        if not (Path(self.lumapi_directory) / "lumapi.py").is_file():
            raise ValueError("请选择包含 lumapi.py 的 Ansys api/python 目录")
        if (
            not Path(self.template_fsp).is_file()
            or Path(self.template_fsp).suffix.lower() != ".fsp"
        ):
            raise ValueError("请选择已跑通并适配的 .fsp 基准模板")
        if not self.template_confirmed or self.process_reference is None:
            raise ValueError("请核对模板约定及当前工艺，然后勾选模板确认项")
        if self.preview_project is None:
            raise ValueError("缺少连接预检的当前设计快照")
        ProjectConfig.model_validate(self.preview_project)
        # BOX, cladding and material names are read from the template at connect
        # time; they are intentionally not required from the user.
        ProcessConfig.model_validate(self.process_reference)
        names = [
            self.solver_name,
            self.source_name,
            self.through_monitor,
            self.drop_monitor,
            self.box_name,
            self.cladding_name,
        ]
        if self.mesh_name:
            names.append(self.mesh_name)
        if any(not name.strip() for name in names) or len(set(names)) != len(names):
            raise ValueError("求解器、光源、监视器和局部网格需要不同且非空的对象路径")
        if any(
            name.removeprefix("::model::") == self.geometry_group
            or name.removeprefix("::model::").startswith(self.geometry_group + "::")
            for name in names
        ):
            raise ValueError("光源、监视器、求解器和网格必须放在可替换几何组外")


class JobStore:
    def __init__(self, workspace: Path):
        self.workspace = workspace.resolve()
        self.state = self.workspace / ".ringforge"
        self.settings_path = self.state / "station.json"
        self.stop_path = self.state / "stop-after-current"

    def settings(self) -> StationSettings:
        if self.settings_path.exists():
            return StationSettings.model_validate_json(self.settings_path.read_text("utf-8"))
        return StationSettings()

    def save_settings(self, settings: StationSettings):
        atomic_write(self.settings_path, settings.model_dump_json(indent=2))

    @contextmanager
    def connect(self):
        self.state.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.state / "jobs.sqlite3", timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("""CREATE TABLE IF NOT EXISTS jobs (
            id TEXT PRIMARY KEY, label TEXT NOT NULL, status TEXT NOT NULL,
            config_json TEXT NOT NULL, config_hash TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            error TEXT, output_dir TEXT, retry_of TEXT)""")
        if "software_version" not in {row[1] for row in db.execute("PRAGMA table_info(jobs)")}:
            db.execute(
                "ALTER TABLE jobs ADD COLUMN software_version TEXT NOT NULL DEFAULT 'unknown'"
            )
        try:
            with db:
                yield db
        finally:
            db.close()

    def enqueue(self, config: ProjectConfig, label: str, retry_of=None) -> str:
        return self.enqueue_many([(config, label)], retry_of=retry_of)[0]

    def enqueue_many(self, entries: list[tuple[ProjectConfig, str]], *, retry_of=None) -> list[str]:
        """Validate every input before one transaction; preserve the preview order."""
        if not entries or len(entries) > 1000:
            raise ValueError("每次入队需要 1–1000 个任务")
        records = []
        for config, label in entries:
            config = ProjectConfig.model_validate(config.input_dict())
            geometry_bundle(config)
            identifier = uuid.uuid4().hex
            now = datetime.now(timezone.utc).isoformat()
            records.append(
                (
                    identifier,
                    label[:200],
                    json.dumps(config.input_dict()),
                    config_hash(config),
                    now,
                    now,
                    retry_of,
                    __version__,
                )
            )
        with self.connect() as db:
            db.executemany(
                "INSERT INTO jobs (id, label, status, config_json, config_hash, created_at, updated_at, retry_of, software_version) VALUES (?, ?, 'pending', ?, ?, ?, ?, ?, ?)",
                records,
            )
        return [record[0] for record in records]

    def rows(self) -> list[dict]:
        with self.connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM jobs ORDER BY rowid")]

    def get(self, identifier) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise ValueError("任务不存在")
            return dict(row)

    def claim(self, identifier) -> dict | None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            changed = db.execute(
                "UPDATE jobs SET status='preparing', updated_at=? WHERE id=? AND status='pending'",
                (datetime.now(timezone.utc).isoformat(), identifier),
            ).rowcount
            return (
                dict(db.execute("SELECT * FROM jobs WHERE id=?", (identifier,)).fetchone())
                if changed
                else None
            )

    def transition(self, identifier, old, new, *, error=None, output_dir=None):
        allowed = {
            "preparing": {"running", "failed"},
            "running": {"exporting", "failed"},
            "exporting": {"succeeded", "failed"},
            "pending": {"cancelled"},
        }
        if new not in allowed.get(old, set()):
            raise ValueError("非法任务状态转换")
        with self.connect() as db:
            if (
                db.execute(
                    "UPDATE jobs SET status=?, updated_at=?, error=?, output_dir=COALESCE(?, output_dir) WHERE id=? AND status=?",
                    (
                        new,
                        datetime.now(timezone.utc).isoformat(),
                        error,
                        output_dir,
                        identifier,
                        old,
                    ),
                ).rowcount
                != 1
            ):
                raise ValueError("任务状态已改变")

    def recover(self):
        # Only the process holding the workstation lease may call this method.
        with self.connect() as db:
            db.execute(
                "UPDATE jobs SET status='interrupted', error='工作进程退出，未确认完成；可复制为重试任务', updated_at=? WHERE status IN ('preparing','running','exporting')",
                (datetime.now(timezone.utc).isoformat(),),
            )

    def retry(self, identifier):
        row = self.get(identifier)
        if row["status"] not in ("failed", "interrupted", "cancelled"):
            raise ValueError("只可重试失败、中断或已取消的任务")
        return self.enqueue(
            ProjectConfig.model_validate_json(row["config_json"]),
            row["label"] + " · 重试",
            identifier,
        )
