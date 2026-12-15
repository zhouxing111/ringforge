"""Reproducible Latin-hypercube designs with fixed coupling-width plateaus."""

import csv
import io
import json

import numpy as np
import scipy
from pydantic import Field, model_validator
from scipy.stats import qmc

from ringforge.config import atomic_write, config_hash
from ringforge.exports import geometry_bundle
from ringforge.models import Model, ProjectConfig
from ringforge.paths import ellipse_perimeter_m

DESIGN = "width_lhs_v1"


class WidthLhsSpec(Model):
    coupling_width_nm: float = Field(default=550, ge=100, le=5000)
    maximum_width_min_nm: float = Field(default=650, ge=100, le=5000)
    maximum_width_max_nm: float = Field(default=850, ge=100, le=5000)
    shape_factor_min: float = Field(default=1, ge=1, le=8)
    shape_factor_max: float = Field(default=4, ge=1, le=8)
    coupling_length_um: float = Field(default=1, gt=0, le=1000)
    max_slope_nm_per_um: float = Field(default=200, gt=0, le=100000)
    count: int = Field(default=32, ge=1, le=128)
    seed: int = Field(default=20261216, ge=0, le=2**31 - 1)

    @model_validator(mode="after")
    def ordered_ranges(self):
        if not self.coupling_width_nm < self.maximum_width_min_nm <= self.maximum_width_max_nm:
            raise ValueError("最粗线宽范围必须递增，且下限大于固定耦合区（最细）线宽")
        if self.shape_factor_min > self.shape_factor_max:
            raise ValueError("过渡指数范围下限不能大于上限")
        if self.count > 1 and all(low == high for low, high in self.bounds().values()):
            raise ValueError("生成多个型号时，至少一个采样参数必须有非零范围")
        return self

    def bounds(self):
        return {
            "maximum_width_nm": (self.maximum_width_min_nm, self.maximum_width_max_nm),
            "shape_factor": (self.shape_factor_min, self.shape_factor_max),
        }


def maximum_width_slope(config) -> float:
    """Exact maximum |dw/ds|, in nm/um, for the continuous sin^(2p) bump."""
    p = config.shape_factor
    transition_um = ellipse_perimeter_m(config) * 1e6 / 2 - config.coupling_length_um
    return float(
        config.delta_width_nm
        * 2
        * p
        * np.pi
        / transition_um
        * ((2 * p - 1) / (2 * p)) ** ((2 * p - 1) / 2)
        / np.sqrt(2 * p)
    )


def generate_width_designs(config: ProjectConfig, spec: WidthLhsSpec):
    """Validate the entire LHS; never silently discard or replace invalid strata."""
    if config.geometry.shape not in ("circle", "ellipse"):
        raise ValueError("请先在几何工作台选择圆环或椭圆环，再生成非均匀线宽 LHS")
    if config.experiment is not None or any(config.variation.model_dump().values()):
        raise ValueError("请先解除已有 L25 记录并将制造扰动归零；LHS 生成的是名义型号")
    bounds = spec.bounds()
    active = [name for name, (low, high) in bounds.items() if low < high]
    unit = (
        qmc.LatinHypercube(d=len(active), seed=spec.seed, optimization="random-cd").random(
            spec.count
        )
        if active
        else np.empty((spec.count, 0))
    )
    entries, models, conditions = [], [], []
    for index in range(spec.count):
        model_id = f"model_{index + 1:04d}"
        parameters = {name: low for name, (low, high) in bounds.items()}
        for column, name in enumerate(active):
            low, high = bounds[name]
            parameters[name] = float(low + unit[index, column] * (high - low))
        data = config.input_dict()
        data["geometry"].update(
            width_mode="coupling_smooth",
            sampling_mode="arclength",
            width_nm=spec.coupling_width_nm,
            delta_width_nm=parameters["maximum_width_nm"] - spec.coupling_width_nm,
            shape_factor=parameters["shape_factor"],
            coupling_length_um=spec.coupling_length_um,
        )
        try:
            candidate = ProjectConfig.model_validate(data)
            slope = maximum_width_slope(candidate.geometry)
            if slope > spec.max_slope_nm_per_um:
                raise ValueError(
                    f"最大线宽变化率 {slope:.2f} nm/µm 超过限制 {spec.max_slope_nm_per_um:g}；"
                    "请收窄最粗线宽/指数范围，或调整平台长度/变化率限制"
                )
            geometry_bundle(candidate)
        except (ValueError, NotImplementedError) as exc:
            raise ValueError(f"{model_id}：{exc}。整批未生成，请调整范围后重新预览") from exc
        models.append(
            {
                "model_id": model_id,
                "config": candidate.input_dict(),
                "config_hash": config_hash(candidate),
                "parameters": {
                    **parameters,
                    "coupling_width_nm": spec.coupling_width_nm,
                    "coupling_length_um": spec.coupling_length_um,
                    "max_slope_nm_per_um": slope,
                },
            }
        )
        entries.append((candidate, f"{model_id} / nominal"))
        conditions.append({"model_id": model_id, "case_id": "nominal", "offsets_nm": {}})
    recipe = {
        "design": DESIGN,
        "base_project": config.input_dict(),
        "specification": spec.model_dump(),
        "model_count": spec.count,
        "cases_per_model": 1,
        "count": spec.count,
        "models": models,
        "conditions": conditions,
        "sampling": {
            "method": "LatinHypercube",
            "optimization": "random-cd",
            "seed": spec.seed,
            "scipy_version": scipy.__version__,
            "parameter_names": active,
            "bounds": bounds,
            "unit_samples": unit.tolist(),
        },
    }
    return entries, recipe


def save_width_model_preview(folder, config, model):
    """Archive exactly the nominal geometry represented in the preview and queue."""
    from ringforge.plotting import render_geometry, render_width_profile

    geometry = geometry_bundle(config)["geometry"]
    atomic_write(folder / "design.json", json.dumps(model, ensure_ascii=False, indent=2))
    atomic_write(folder / "geometry.json", json.dumps(geometry, ensure_ascii=False, indent=2))
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["arclength_um", "width_nm"])
    for s, width in zip(geometry["arclength_m"], geometry["width_profile_m"]):
        writer.writerow([s * 1e6, width * 1e9])
    writer.writerow(
        [geometry["metrics"]["analytic_perimeter_um"], geometry["width_profile_m"][0] * 1e9]
    )
    atomic_write(folder / "width_profile.csv", stream.getvalue())
    atomic_write(folder / "geometry.svg", render_geometry(geometry, config).decode("utf-8"))
    atomic_write(folder / "width_profile.svg", render_width_profile(geometry).decode("utf-8"))
