"""Centered strength-two L25 designs with explicit nanometre offsets."""

import csv
import hashlib
import io
import json
import os
import random
import tempfile
import uuid
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

from ringforge import __version__
from ringforge.config import atomic_write, config_hash
from ringforge.exports import geometry_bundle
from ringforge.models import FACTOR_KEYS, FactorKey, Model, OrthogonalTrace, ProjectConfig

DEFAULT_LEVELS = (-5.0, -3.0, 0.0, 3.0, 5.0)


class OrthogonalSpec(Model):
    levels_nm: dict[FactorKey, tuple[float, float, float, float, float]] = Field(
        default_factory=lambda: {key: DEFAULT_LEVELS for key in FACTOR_KEYS}
    )
    width_scope: Literal["ring_only", "ring_and_bus"] = "ring_only"
    random_seed: int | None = Field(default=None, ge=0, le=4294967295)
    nominal_first: bool = True

    @model_validator(mode="after")
    def valid_levels(self):
        if set(self.levels_nm) != set(FACTOR_KEYS):
            raise ValueError("请为半径、间隙、线宽、刻蚀四个因素分别指定五个水平")
        for key, levels in self.levels_nm.items():
            if levels[2] != 0 or any(a >= b for a, b in zip(levels, levels[1:])):
                raise ValueError(f"{key}：五个水平必须递增、互不重复，第三水平必须为 0 nm")
        return self


def l25_indices() -> list[tuple[int, int, int, int]]:
    """First four L25 columns, with level permutations placing nominal at row 13."""
    return [(i, j, (i + j - 2) % 5, (2 * i + j - 4) % 5) for i in range(5) for j in range(5)]


def check_orthogonality(rows):
    if len(rows) != 25 or any(len(row) != 4 for row in rows):
        raise ValueError("L25 必须是 25 行、4 因素")
    for column in range(4):
        if Counter(row[column] for row in rows) != Counter({level: 5 for level in range(5)}):
            raise ValueError("正交表的单因素水平不平衡")
    for a, b in combinations(range(4), 2):
        if Counter((row[a], row[b]) for row in rows) != Counter(
            {(i, j): 1 for i in range(5) for j in range(5)}
        ):
            raise ValueError("正交表的二因素组合不平衡")


def orthogonal_baselines(
    nominal: ProjectConfig, *, pilot: bool = False
) -> dict[str, ProjectConfig]:
    if not pilot:
        return {"CURRENT": nominal}
    from ringforge.benchmarks import pilot_config, pilot_manifest

    result = {}
    for design in pilot_manifest()["designs"]:
        reference = pilot_config(design["id"])
        data = nominal.input_dict()
        data["geometry"] = reference.input_dict()["geometry"]
        data["geometry"].update(gap_nm=nominal.geometry.gap_nm, width_nm=nominal.geometry.width_nm)
        data["source_reference"] = reference.source_reference
        result[design["id"]] = ProjectConfig.model_validate(data)
    return result


@dataclass
class OrthogonalCase:
    config: ProjectConfig
    metrics: dict

    @property
    def label(self):
        trace = self.config.experiment
        return f"{trace.design_id} · L25-{trace.row:02d}" + (
            " · 名义" if not any(trace.offsets_nm.values()) else ""
        )


@dataclass
class OrthogonalBatch:
    batch_id: str
    spec: OrthogonalSpec
    baselines: dict[str, ProjectConfig]
    cases: list[OrthogonalCase]

    def manifest(self):
        return {
            "schema_version": "1.0",
            "design": "L25_5_4_centered_v1",
            "batch_id": self.batch_id,
            "software_version": __version__,
            "factor_order": list(FACTOR_KEYS),
            "offset_unit": "nm",
            "case_count": len(self.cases),
            "cases_per_design": 25,
            "orthogonal_strength": 2,
            "pair_combination_repetitions": 1,
            "spec": self.spec.model_dump(),
            "baselines": {
                name: {"config_hash": config_hash(config), "config": config.input_dict()}
                for name, config in self.baselines.items()
            },
            "cases": [
                {
                    "label": case.label,
                    "config_hash": config_hash(case.config),
                    "experiment": case.config.experiment.model_dump(),
                    "metrics": case.metrics,
                }
                for case in self.cases
            ],
            "solver_executed": False,
            "interpretation": "balanced main-effect screening; interactions are not independently resolved",
            "construction": "GF(5): columns i,j,i+j-2,2*i+j-4 modulo 5; row 13 is nominal",
            "reference": "https://www.york.ac.uk/depts/maths/tables/l25.htm",
        }


def generate_orthogonal_batch(
    baselines: dict[str, ProjectConfig],
    spec: OrthogonalSpec | None = None,
    *,
    batch_id: str | None = None,
) -> OrthogonalBatch:
    spec = OrthogonalSpec.model_validate((spec or OrthogonalSpec()).model_dump())
    if not baselines or len(baselines) > 40:
        raise ValueError("每批需要 1–40 个名义设计")
    matrix = l25_indices()
    check_orthogonality(matrix)
    identifier = batch_id or uuid.uuid4().hex
    frozen, candidates = {}, []
    for name, baseline in baselines.items():
        baseline = ProjectConfig.model_validate(baseline.input_dict())
        if baseline.experiment is not None:
            raise ValueError("当前设计已有正交关联，请先解除关联后设置新的名义值")
        if any(baseline.variation.model_dump().values()):
            raise ValueError("请先将制造扰动清零；L25 的四个偏差独立施加，不叠加旧 CD / 间隙扰动")
        frozen[name] = baseline
        nominal = {
            "radius": baseline.geometry.radius_um * 1000,
            "gap": baseline.geometry.gap_nm,
            "width": baseline.geometry.width_nm,
            "etch": baseline.process.etch_depth_nm,
        }
        for row, indices in enumerate(matrix, 1):
            offsets = {key: spec.levels_nm[key][index] for key, index in zip(FACTOR_KEYS, indices)}
            data = baseline.input_dict()
            data["geometry"]["radius_um"] = (nominal["radius"] + offsets["radius"]) / 1000
            data["geometry"]["gap_nm"] = nominal["gap"] + offsets["gap"]
            data["geometry"]["width_nm"] = nominal["width"] + offsets["width"]
            if spec.width_scope == "ring_and_bus":
                data["geometry"]["bus_width_nm"] += offsets["width"]
            data["process"]["etch_depth_nm"] = nominal["etch"] + offsets["etch"]
            data["experiment"] = OrthogonalTrace(
                batch_id=identifier,
                design_id=name,
                row=row,
                execution_order=1,
                baseline_hash=config_hash(baseline),
                nominal_nm=nominal,
                nominal_bus_width_nm=baseline.geometry.bus_width_nm,
                offsets_nm=offsets,
                levels_nm=spec.levels_nm,
                level_indices=dict(zip(FACTOR_KEYS, indices)),
                width_scope=spec.width_scope,
                random_seed=spec.random_seed,
                nominal_first=spec.nominal_first,
            ).model_dump()
            try:
                config = ProjectConfig.model_validate(data)
                metrics = geometry_bundle(config)["geometry"]["metrics"]
            except (ValueError, NotImplementedError) as exc:
                raise ValueError(f"{name} / L25-{row:02d}：{exc}") from exc
            candidates.append(OrthogonalCase(config, metrics))
    if spec.random_seed is not None:
        random.Random(spec.random_seed).shuffle(candidates)
    if spec.nominal_first:
        candidates.sort(key=lambda case: any(case.config.experiment.offsets_nm.values()))
    for order, case in enumerate(candidates, 1):
        case.config.experiment.execution_order = order
    return OrthogonalBatch(identifier, spec, frozen, candidates)


def export_orthogonal_batch(batch: OrthogonalBatch, output: Path) -> dict:
    output = output.resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("导出目录必须不存在或为空，避免覆盖已有工况或结果")
    output.parent.mkdir(parents=True, exist_ok=True)
    report = batch.manifest()
    columns = [
        "design_id",
        "case_id",
        "execution_order",
        *[key + "_offset_nm" for key in FACTOR_KEYS],
        "radius_um",
        "gap_nm",
        "width_nm",
        "bus_width_nm",
        "etch_depth_nm",
        "slab_thickness_nm",
        "config_hash",
    ]
    with tempfile.TemporaryDirectory(prefix=".ringforge-l25-", dir=output.parent) as temporary:
        root = Path(temporary) / "batch"
        root.mkdir()
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(columns)
        for case in batch.cases:
            config = case.config
            trace = config.experiment
            folder = root / trace.design_id / f"L25-{trace.row:02d}"
            folder.mkdir(parents=True)
            payload = json.dumps(config.input_dict(), ensure_ascii=False, indent=2, allow_nan=False)
            atomic_write(folder / "config.json", payload)
            atomic_write(
                folder / "geometry.json",
                json.dumps(geometry_bundle(config), ensure_ascii=False, allow_nan=False),
            )
            writer.writerow(
                [
                    trace.design_id,
                    f"L25-{trace.row:02d}",
                    trace.execution_order,
                    *[trace.offsets_nm[key] for key in FACTOR_KEYS],
                    config.geometry.radius_um,
                    config.geometry.gap_nm,
                    config.geometry.width_nm,
                    config.geometry.bus_width_nm,
                    config.process.etch_depth_nm,
                    config.process.slab_thickness_nm,
                    config_hash(config),
                ]
            )
        csv_content = stream.getvalue()
        atomic_write(root / "conditions.csv", csv_content)
        report["conditions_csv_sha256"] = hashlib.sha256(csv_content.encode("utf-8")).hexdigest()
        atomic_write(
            root / "manifest.json",
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False),
        )
        if output.exists():
            output.rmdir()
        os.replace(root, output)
    return report
