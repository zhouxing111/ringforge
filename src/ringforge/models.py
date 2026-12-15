"""Versioned, unit-explicit contracts shared by the CLI, HTTP API and adapters."""

import math
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class ProcessConfig(Model):
    platform: str = Field(min_length=1, max_length=120)
    substrate: Literal["SOI"] = "SOI"
    waveguide_type: Literal["rib", "strip"] = "rib"
    silicon_thickness_nm: float = Field(gt=0, le=2000)
    etch_depth_nm: float = Field(gt=0, le=2000)
    box_thickness_nm: float | None = Field(default=None, gt=0, le=100000)
    upper_cladding: str | None = Field(default=None, max_length=120)
    sidewall_angle_deg: float | None = Field(default=None, gt=0, le=90)
    core_material: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def valid_section(self):
        if self.etch_depth_nm > self.silicon_thickness_nm:
            raise ValueError("刻蚀深度不能超过顶硅厚度")
        if self.waveguide_type == "strip" and self.etch_depth_nm != self.silicon_thickness_nm:
            raise ValueError("strip 波导必须完全刻蚀；部分刻蚀请选择 rib")
        return self

    @computed_field
    @property
    def slab_thickness_nm(self) -> float:
        return self.silicon_thickness_nm - self.etch_depth_nm


class OpticalConfig(Model):
    band: str = Field(max_length=40)
    wavelength_start_nm: float = Field(gt=0)
    wavelength_stop_nm: float = Field(gt=0)
    wavelength_center_nm: float = Field(gt=0)
    polarization: Literal["TE0", "TM0"] = "TE0"

    @model_validator(mode="after")
    def ordered_band(self):
        if not self.wavelength_start_nm < self.wavelength_center_nm < self.wavelength_stop_nm:
            raise ValueError("波长必须满足 start < center < stop")
        return self


class GeometryConfig(Model):
    shape: Literal["circle", "ellipse", "racetrack", "width_modulated"] = "circle"
    width_mode: Literal["uniform", "segment_sine", "coupling_smooth", "legacy_theta"] = "uniform"
    sampling_mode: Literal["auto", "arclength"] = "auto"
    radius_um: float = Field(default=8, ge=1, le=1000)
    axis_ratio: float = Field(default=1, ge=1, le=5)
    straight_length_um: float = Field(default=4.5, ge=0, le=1000)
    width_nm: float = Field(default=450, ge=100, le=5000)
    bus_width_nm: float = Field(default=450, ge=100, le=5000)
    gap_nm: float = Field(default=180, ge=10, le=5000)
    delta_width_nm: float = Field(default=0, ge=0, le=5000)
    shape_factor: float = Field(default=1, ge=1, le=8)
    coupling_length_um: float | None = Field(default=None, gt=0, le=1000)
    bus_extension_um: float = Field(default=3, ge=0.5, le=100)
    samples: int = Field(default=512, ge=128, le=2048)

    @model_validator(mode="before")
    @classmethod
    def preserve_legacy_width(cls, value):
        if (
            isinstance(value, dict)
            and value.get("shape") == "width_modulated"
            and "width_mode" not in value
        ):
            return {**value, "width_mode": "legacy_theta"}
        return value

    @model_validator(mode="after")
    def consistent_shape(self):
        if self.samples % 4:
            raise ValueError("samples 必须为 4 的倍数，以覆盖四个耦合极点")
        if self.shape in ("circle", "racetrack") and self.axis_ratio != 1:
            raise ValueError("圆形和跑道形要求 axis_ratio=1")
        if self.width_mode == "uniform" and self.delta_width_nm != 0:
            raise ValueError("等宽模式要求 delta_width_nm=0")
        if self.width_mode == "coupling_smooth":
            from scipy.special import ellipe

            if self.shape not in ("circle", "ellipse"):
                raise ValueError("固定耦合区变宽目前支持圆环和椭圆环")
            perimeter_um = 4 * self.radius_um * self.axis_ratio * ellipe(1 - self.axis_ratio**-2)
            if self.coupling_length_um is None or self.coupling_length_um >= perimeter_um / 2:
                raise ValueError("每个耦合区平台长度必须大于零且小于半环周长")
            if self.width_nm + self.delta_width_nm > 5000:
                raise ValueError("最粗线宽不能超过 5000 nm")
        if self.width_mode == "legacy_theta" and self.shape not in (
            "width_modulated",
            "circle",
            "ellipse",
        ):
            raise ValueError("旧版角度线宽不支持跑道形，请选择分段弧长模式")
        if (
            self.width_mode == "legacy_theta"
            and self.shape != "width_modulated"
            and self.delta_width_nm != 0
        ):
            raise ValueError("旧版变宽请使用 width_modulated，或选择新的分段弧长模式")
        if self.shape == "width_modulated" and self.width_mode != "legacy_theta":
            raise ValueError("width_modulated 是旧版兼容形状；新模式请选择圆形或椭圆形")
        return self


class SimulationConfig(Model):
    backend: Literal["lumerical"] = "lumerical"
    mesh_accuracy: int = Field(default=2, ge=1, le=8)
    simulation_time_ps: float = Field(default=20, gt=0, le=100000)
    auto_shutoff: float = Field(default=1e-5, gt=0, lt=1)
    boundary: Literal["PML"] = "PML"
    dimension: Literal["3D"] = "3D"
    wavelength_points: int = Field(default=1001, ge=50, le=100000)


class VariationConfig(Model):
    cd_bias_nm: float = Field(default=0, ge=-200, le=200)
    etch_bias_nm: float = Field(default=0, ge=-100, le=100)
    silicon_bias_nm: float = Field(default=0, ge=-100, le=100)
    gap_bias_nm: float = Field(default=0, ge=-200, le=200)


FACTOR_KEYS = ("radius", "gap", "width", "etch")
FactorKey = Literal["radius", "gap", "width", "etch"]


class OrthogonalTrace(Model):
    design: Literal["L25_5_4_centered_v1"] = "L25_5_4_centered_v1"
    batch_id: str = Field(pattern=r"^[a-f0-9]{32}$")
    design_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,60}$")
    row: int = Field(ge=1, le=25)
    execution_order: int = Field(ge=1)
    baseline_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    nominal_nm: dict[FactorKey, float]
    nominal_bus_width_nm: float
    offsets_nm: dict[FactorKey, float]
    levels_nm: dict[FactorKey, tuple[float, float, float, float, float]]
    level_indices: dict[FactorKey, int]
    width_scope: Literal["ring_only", "ring_and_bus"] = "ring_only"
    random_seed: int | None = Field(default=None, ge=0, le=4294967295)
    nominal_first: bool = True

    @model_validator(mode="after")
    def consistent_design(self):
        for values in (self.nominal_nm, self.offsets_nm, self.levels_nm, self.level_indices):
            if set(values) != set(FACTOR_KEYS):
                raise ValueError("正交记录必须包含 radius、gap、width、etch 四个因素")
        i, j = divmod(self.row - 1, 5)
        expected = (i, j, (i + j - 2) % 5, (2 * i + j - 4) % 5)
        for key, index in zip(FACTOR_KEYS, expected):
            levels = self.levels_nm[key]
            if levels[2] != 0 or any(a >= b for a, b in zip(levels, levels[1:])):
                raise ValueError("五个偏差水平必须递增，第三水平必须是 0 nm")
            if self.level_indices[key] != index or self.offsets_nm[key] != levels[index]:
                raise ValueError("正交行号、水平编号与偏差值不一致")
        return self


class ProjectConfig(Model):
    schema_version: Literal["1.0"] = "1.0"
    source_reference: str | None = Field(default=None, max_length=200)
    experiment: OrthogonalTrace | None = None
    process: ProcessConfig
    optical: OpticalConfig
    geometry: GeometryConfig = Field(default_factory=GeometryConfig)
    simulation: SimulationConfig = Field(default_factory=SimulationConfig)
    variation: VariationConfig = Field(default_factory=VariationConfig)

    @model_validator(mode="after")
    def orthogonal_parameters_match_trace(self):
        trace = self.experiment
        if trace is None:
            return self
        if any(self.variation.model_dump().values()):
            raise ValueError("正交工况不能叠加旧制造扰动；请生成新的工况或解除正交关联")
        actual = {
            "radius": self.geometry.radius_um * 1000,
            "gap": self.geometry.gap_nm,
            "width": self.geometry.width_nm,
            "etch": self.process.etch_depth_nm,
        }
        for key, value in actual.items():
            if not math.isclose(
                value, trace.nominal_nm[key] + trace.offsets_nm[key], rel_tol=1e-12, abs_tol=1e-9
            ):
                raise ValueError(f"{key} 实际值与正交记录不一致；编辑派生设计前请解除正交关联")
        bus = trace.nominal_bus_width_nm + (
            trace.offsets_nm["width"] if trace.width_scope == "ring_and_bus" else 0
        )
        if not math.isclose(self.geometry.bus_width_nm, bus, rel_tol=1e-12, abs_tol=1e-9):
            raise ValueError("总线宽度与正交线宽作用范围不一致")
        return self

    def input_dict(self) -> dict:
        """Computed fields are output-only and must never re-enter configuration."""
        data = self.model_dump()
        data["process"].pop("slab_thickness_nm", None)
        # Preserve existing project hashes when the new profile is unused.
        if data["geometry"]["coupling_length_um"] is None:
            data["geometry"].pop("coupling_length_um")
        return data

    def readiness(self) -> dict:
        missing = [
            key
            for key in ("box_thickness_nm", "upper_cladding", "sidewall_angle_deg", "core_material")
            if getattr(self.process, key) in (None, "")
        ]
        return {
            "geometry_ready": True,
            "process_complete": not missing,
            "missing_process_fields": missing,
            "solver_connected": False,
            "simulation_ready": False,
            "note": "静态配置检查不代表仿真就绪；请在仿真队列连接模板并通过工作站预检与物理验收",
        }
