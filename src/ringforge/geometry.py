"""Pure planar geometry. Every coordinate in the public geometry result is SI (m)."""

from copy import deepcopy

import numpy as np
from shapely.geometry import LinearRing, Polygon

from ringforge.models import GeometryConfig, ProjectConfig
from ringforge.paths import (
    ellipse_perimeter_m,
    racetrack_frame,
    sample_path,
    sample_width,
    smooth_bend_increment,
)


class GeometryError(ValueError):
    pass


def generate_centerline(config: GeometryConfig) -> tuple[np.ndarray, np.ndarray]:
    frame = sample_path(config)
    return frame.parameter, frame.center


def generate_width_profile(config: GeometryConfig, theta: np.ndarray) -> np.ndarray:
    if config.width_mode == "uniform":
        return np.full(len(theta), config.width_nm * 1e-9)
    if config.width_mode == "legacy_theta":
        increment = np.abs(np.cos(theta)) ** (2 * config.shape_factor)
    elif config.shape == "racetrack":
        _, _, _, local, curved, _ = racetrack_frame(config, theta)
        increment = np.where(curved, np.abs(np.sin(np.pi * local)) ** (2 * config.shape_factor), 0)
    else:
        from scipy.special import ellipeinc

        a = config.radius_um * 1e-6 * config.axis_ratio
        m = 1 - config.axis_ratio**-2
        local = np.mod(2 * a * ellipeinc(theta - np.pi / 2, m) / ellipse_perimeter_m(config), 1)
        increment = (
            smooth_bend_increment(config, local)
            if config.width_mode == "coupling_smooth"
            else np.abs(np.sin(np.pi * local)) ** (2 * config.shape_factor)
        )
    return (config.width_nm + config.delta_width_nm * increment) * 1e-9


def generate_boundaries(
    config: GeometryConfig, theta: np.ndarray, centerline: np.ndarray, width: np.ndarray
):
    b = config.radius_um * 1e-6
    a = b * config.axis_ratio
    if config.shape == "racetrack":
        _, normal, _, _, _, _ = racetrack_frame(config, theta)
    else:
        normal = np.column_stack((b * np.cos(theta), a * np.sin(theta)))
        normal /= np.linalg.norm(normal, axis=1)[:, None]
    return centerline - normal * width[:, None] / 2, centerline + normal * width[:, None] / 2


def calculate_curvature(config: GeometryConfig, theta: np.ndarray) -> np.ndarray:
    if config.shape == "racetrack":
        return racetrack_frame(config, theta)[2]
    b = config.radius_um * 1e-6
    a = b * config.axis_ratio
    return a * b / (a * a * np.sin(theta) ** 2 + b * b * np.cos(theta) ** 2) ** 1.5


def generate_bus(config: GeometryConfig, outer: np.ndarray) -> list[np.ndarray]:
    x = float(np.max(np.abs(outer[:, 0]))) + config.bus_extension_um * 1e-6
    edge = float(np.max(np.abs(outer[:, 1]))) + config.gap_nm * 1e-9
    w = config.bus_width_nm * 1e-9
    return [
        np.array([[-x, -edge - w], [x, -edge - w], [x, -edge], [-x, -edge]]),
        np.array([[-x, edge], [x, edge], [x, edge + w], [-x, edge + w]]),
    ]


def generate_geometry(config: GeometryConfig) -> dict:
    frame = sample_path(config)
    center, curvature = frame.center, frame.curvature
    width = sample_width(config, frame)
    inner = center - frame.normal * width[:, None] / 2
    outer = center + frame.normal * width[:, None] / 2
    # GEOS predicates run in micrometres to avoid numerical tolerances on SI-sized polygons.
    inner_poly, outer_poly = Polygon(inner * 1e6), Polygon(outer * 1e6)
    ring = Polygon(outer * 1e6, [inner * 1e6])
    if (
        not LinearRing(inner * 1e6).is_simple
        or not LinearRing(outer * 1e6).is_simple
        or not inner_poly.is_valid
        or not outer_poly.contains(inner_poly)
        or not ring.is_valid
        or ring.area <= 0
    ):
        raise GeometryError("几何边界自相交或内外边界重叠；请减小宽度、轴比或增加半径")
    if np.any(curvature * width / 2 >= 0.95):
        raise GeometryError("局部半宽接近曲率半径；法向偏置不再可靠")
    buses = generate_bus(config, outer)
    if config.width_mode == "coupling_smooth":
        reference_y = config.radius_um * 1e-6 + config.width_nm * 1e-9 / 2
        if np.max(np.abs(outer[:, 1])) > reference_y + 1e-12:
            raise GeometryError("弯曲区增宽超出耦合区外缘；请减小增宽或调整过渡形状以保持耦合位置")
    gaps = [ring.distance(Polygon(bus * 1e6)) * 1e-6 for bus in buses]
    if min(gaps) < config.gap_nm * 1e-9 - 1e-12:
        raise GeometryError("实际总线间隙小于设定值")
    length = float(np.linalg.norm(np.roll(center, -1, axis=0) - center, axis=1).sum())
    # Two simply connected half-ring polygons; no ambiguous polygon-with-hole in solver APIs.
    count = len(center)
    half = count // 2
    sectors = []
    for ids in (np.arange(0, half + 1), np.arange(half, count + 1) % count):
        sectors.append(np.vstack((outer[ids], inner[ids[::-1]])).tolist())
    bus_y = [float(np.mean(bus[:, 1])) for bus in buses]
    x_end = float(buses[0][1, 0])
    checks = [
        {"name": "边界与拓扑", "status": "pass", "detail": "无自相交、无边界重叠"},
        {
            "name": "总线间隙",
            "status": "pass",
            "detail": f"最小 {min(gaps) * 1e9:.2f} nm（采样轮廓）",
        },
        {
            "name": "局部曲率",
            "status": "pass",
            "detail": f"最小曲率半径 {1 / max(curvature) * 1e6:.3f} µm",
        },
        {"name": "工艺 DRC", "status": "unverified", "detail": "未接入代工厂规则"},
    ]
    return {
        "schema_version": "1.0",
        "coordinate_unit": "m",
        "parameters": config.model_dump(),
        "centerline": center.tolist(),
        "inner_boundary": inner.tolist(),
        "outer_boundary": outer.tolist(),
        "width_profile_m": width.tolist(),
        "arclength_m": frame.arclength_m.tolist(),
        "arclength_origin": frame.origin,
        "segment_names": frame.segment_names,
        "curvature_per_m": curvature.tolist(),
        "ring_polygons": sectors,
        "bus_polygons": [bus.tolist() for bus in buses],
        "ports": {
            "input": [-x_end, bus_y[0]],
            "through": [x_end, bus_y[0]],
            "drop": [-x_end, bus_y[1]],
            "add": [x_end, bus_y[1]],
        },
        "metrics": {
            "perimeter_um": length * 1e6,
            "analytic_perimeter_um": frame.perimeter_m * 1e6,
            "discretization_length_error_um": abs(frame.perimeter_m - length) * 1e6,
            "sample_count": count,
            "area_um2": ring.area,
            "min_curvature_radius_um": float(1 / max(curvature) * 1e6),
            "min_gap_nm": min(gaps) * 1e9,
            "width_min_nm": float(min(width) * 1e9),
            "width_max_nm": float(max(width) * 1e9),
        },
        "validation": checks,
    }


def apply_process_bias(project: ProjectConfig) -> ProjectConfig:
    """CD is total width bias, shared by ring and buses. Fixed centreline => gap - CD."""
    data = deepcopy(project.input_dict())
    variation = project.variation
    data["process"]["silicon_thickness_nm"] += variation.silicon_bias_nm
    data["process"]["etch_depth_nm"] += variation.etch_bias_nm
    data["geometry"]["width_nm"] += variation.cd_bias_nm
    data["geometry"]["bus_width_nm"] += variation.cd_bias_nm
    data["geometry"]["gap_nm"] += variation.gap_bias_nm - variation.cd_bias_nm
    data["variation"] = {key: 0 for key in data["variation"]}
    return ProjectConfig.model_validate(data)
