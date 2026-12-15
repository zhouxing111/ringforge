"""Read-only legacy discovery plus explicit, provenance-preserving CSV imports."""

import csv
import hashlib
import io
import json
import os
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import numpy as np
from pydantic import Field, model_validator

from ringforge.config import atomic_write
from ringforge.models import Model

MAX_CSV_BYTES = 2_000_000
COLUMN_ALIASES = {
    "through": ("through_T", "through_export_raw", "through"),
    "drop": ("drop_forward_T", "drop_forward_sign_corrected", "drop"),
}


@dataclass
class Spectrum:
    id: str
    label: str
    source: str
    sha256: str
    wavelength_nm: np.ndarray
    channels: dict[str, np.ndarray]
    notes: list[str]

    def summary(self) -> dict:
        return {
            "id": self.id,
            "label": self.label,
            "source": self.source,
            "sha256": self.sha256,
            "samples": len(self.wavelength_nm),
            "channels": list(self.channels),
            "wavelength_min_nm": float(self.wavelength_nm[0]),
            "wavelength_max_nm": float(self.wavelength_nm[-1]),
            "notes": self.notes,
        }


class ImportSpec(Model):
    filename: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=MAX_CSV_BYTES)
    wavelength_column: str = "wavelength_nm"
    through_column: str | None = "through"
    drop_column: str | None = "drop"
    wavelength_unit: Literal["nm", "um", "m"] = "nm"
    power_unit: Literal["linear", "dB"] = "linear"
    drop_sign: Literal[1, -1] = 1

    @model_validator(mode="after")
    def selected_channels(self):
        if not self.through_column and not self.drop_column:
            raise ValueError("至少选择一个 Through 或 Drop 列")
        columns = [x for x in (self.wavelength_column, self.through_column, self.drop_column) if x]
        if len(set(columns)) != len(columns):
            raise ValueError("波长与功率通道必须使用不同的列")
        if self.power_unit == "dB" and self.drop_sign == -1:
            raise ValueError("dB 数据不允许翻转符号；请先按 10log10(P) 导出")
        return self


def read_csv(spec: ImportSpec, dataset_id: str, source: str) -> Spectrum:
    raw = spec.text.encode("utf-8")
    if len(raw) > MAX_CSV_BYTES:
        raise ValueError("CSV 文件不能超过 2 MB")
    reader = csv.DictReader(io.StringIO(spec.text.lstrip("\ufeff")))
    if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise ValueError("CSV 表头缺失或包含重复列")
    selected = {
        key: col
        for key, col in (("through", spec.through_column), ("drop", spec.drop_column))
        if col
    }
    required = [spec.wavelength_column, *selected.values()]
    if any(col not in reader.fieldnames for col in required):
        raise ValueError(f"CSV 缺少指定列；需要 {required}")
    try:
        rows = [[float(row[col]) for col in required] for row in reader]
        data = np.asarray(rows, dtype=float)
    except (TypeError, ValueError, KeyError) as exc:
        raise ValueError("CSV 有非数值或缺失数据；请先修复后再导入") from exc
    if len(data) < 5 or data.ndim != 2 or not np.isfinite(data).all():
        raise ValueError("至少需要 5 个有效样本，且不得含 NaN / Inf")
    x = data[:, 0] * {"nm": 1, "um": 1000, "m": 1e9}[spec.wavelength_unit]
    order = np.argsort(x)
    x = x[order]
    if np.any(x <= 0) or np.any(np.diff(x) <= 0):
        raise ValueError("波长必须为正且无重复；降序数据会自动排序")
    channels = {}
    for i, name in enumerate(selected, 1):
        values = data[order, i]
        if spec.power_unit == "dB":
            with np.errstate(over="ignore"):
                values = 10 ** (values / 10)
        elif name == "drop":
            values = values * spec.drop_sign
        if np.any(values < 0) or not np.isfinite(values).all():
            raise ValueError(f"{name} 功率含负数或溢出；请核对单位与 Drop 符号约定")
        channels[name] = values
    notes = ["功率归一化与数值收敛尚未验证；光谱未绑定当前工艺配置。"]
    if spec.drop_sign == -1:
        notes.append("已按操作者指定的 Drop 监视器方向乘以 −1，原始文件保留。")
    if any(col.startswith("drop_forward") for col in selected.values()):
        notes.append("使用历史处理表中已经过方向修正的 Drop 列，未再次改变符号。")
    return Spectrum(
        dataset_id,
        Path(spec.filename).stem,
        source,
        hashlib.sha256(raw).hexdigest(),
        x,
        channels,
        notes,
    )


class DatasetCatalog:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.import_dir = self.root / ".ringforge" / "imports"
        self.datasets: dict[str, Spectrum] = {}
        self.errors: list[dict] = []
        self.refresh()

    def refresh(self):
        datasets, errors = {}, []
        excluded = {".venv", ".git", ".ringforge", "node_modules", "dist", "build"}
        for folder, dirs, names in os.walk(self.root, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in excluded and not d.startswith("."))
            for name in sorted(names):
                path = Path(folder) / name
                if path.suffix.lower() != ".csv" or path.is_symlink():
                    continue
                if (
                    not path.resolve().is_relative_to(self.root)
                    or path.stat().st_size > MAX_CSV_BYTES
                ):
                    continue
                try:
                    content = path.read_bytes().decode("utf-8")
                    header = next(csv.reader(io.StringIO(content.lstrip("\ufeff"))), [])
                    if "wavelength_nm" not in header:
                        continue
                    columns = {
                        k: next((c for c in aliases if c in header), None)
                        for k, aliases in COLUMN_ALIASES.items()
                    }
                    if not any(columns.values()):
                        continue
                    relative = path.relative_to(self.root).as_posix()
                    key = hashlib.sha256(relative.encode()).hexdigest()[:16]
                    spec = ImportSpec(
                        filename=name,
                        text=content,
                        through_column=columns["through"],
                        drop_column=columns["drop"],
                    )
                    spectrum = read_csv(spec, key, relative)
                    if name.startswith("case_"):
                        spectrum.label = "O-band · " + path.stem.replace("case_", "Case ")
                    elif "Cband" in relative:
                        spectrum.label = "C-band · Standard ring"
                    datasets[key] = spectrum
                except (ValueError, OSError) as exc:
                    errors.append({"source": str(path.relative_to(self.root)), "error": str(exc)})
        if self.import_dir.exists():
            for metadata in sorted(self.import_dir.glob("*.json")):
                try:
                    settings = json.loads(metadata.read_text(encoding="utf-8"))
                    key = metadata.stem
                    content = metadata.with_suffix(".csv").read_bytes().decode("utf-8")
                    spec = ImportSpec(text=content, **settings)
                    datasets[key] = read_csv(spec, key, f".ringforge/imports/{key}.csv")
                except (ValueError, OSError, TypeError) as exc:
                    errors.append({"source": metadata.name, "error": str(exc)})
        registry = self.root / ".ringforge" / "jobs.sqlite3"
        if registry.exists():
            try:
                with sqlite3.connect(registry.as_uri() + "?mode=ro", uri=True) as db:
                    outputs = db.execute(
                        "SELECT id, label, output_dir FROM jobs "
                        "WHERE status='succeeded' AND output_dir IS NOT NULL"
                    ).fetchall()
                for identifier, label, output_dir in outputs:
                    path = Path(output_dir) / "spectrum.csv"
                    if path.resolve().is_relative_to(self.root):
                        continue  # Already discovered by the local workspace scan.
                    try:
                        if (
                            path.is_symlink()
                            or not path.is_file()
                            or path.stat().st_size > MAX_CSV_BYTES
                        ):
                            continue
                        key = "job-" + identifier
                        spec = ImportSpec(
                            filename=path.name,
                            text=path.read_text("utf-8"),
                            through_column="through_T",
                            drop_column="drop_forward_T",
                        )
                        spectrum = read_csv(spec, key, str(path))
                        spectrum.label = label
                        datasets[key] = spectrum
                    except (OSError, ValueError) as exc:
                        errors.append({"source": str(path), "error": str(exc)})
            except sqlite3.Error as exc:
                errors.append({"source": str(registry), "error": str(exc)})
        self.datasets, self.errors = datasets, errors

    def get(self, dataset_id: str) -> Spectrum:
        if dataset_id not in self.datasets:
            raise KeyError("找不到数据集；请刷新目录")
        return self.datasets[dataset_id]

    def import_csv(self, spec: ImportSpec) -> Spectrum:
        key = "import-" + uuid.uuid4().hex[:16]
        spectrum = read_csv(spec, key, f".ringforge/imports/{key}.csv")
        atomic_write(self.import_dir / f"{key}.csv", spec.text)
        atomic_write(
            self.import_dir / f"{key}.json",
            json.dumps(spec.model_dump(exclude={"text"}), ensure_ascii=False, indent=2),
        )
        self.datasets[key] = spectrum
        return spectrum
