"""Analytic centreline frames and arc-length sampling for the supported ring families."""

from dataclasses import dataclass

import numpy as np
from scipy.special import ellipe, ellipeinc

from ringforge.models import GeometryConfig


@dataclass
class PathFrame:
    parameter: np.ndarray
    center: np.ndarray
    normal: np.ndarray
    curvature: np.ndarray
    arclength_m: np.ndarray
    perimeter_m: float
    segment_u: np.ndarray
    curved: np.ndarray
    segment_names: list[str]
    origin: str


def ellipse_perimeter_m(config: GeometryConfig) -> float:
    b = config.radius_um * 1e-6
    a = b * config.axis_ratio
    return float(4 * a * ellipe(1 - (b / a) ** 2))


def racetrack_frame(config: GeometryConfig, s: np.ndarray):
    radius = config.radius_um * 1e-6
    straight = config.straight_length_um * 1e-6
    arc = np.pi * radius
    perimeter = 2 * arc + 2 * straight
    center, tangent = np.zeros((len(s), 2)), np.zeros((len(s), 2))
    curvature, local = np.zeros(len(s)), np.zeros(len(s))
    names = np.full(len(s), "top_straight", dtype=object)
    top_first = s < straight / 2
    left = (s >= straight / 2) & (s < straight / 2 + arc)
    bottom = (s >= straight / 2 + arc) & (s < straight * 1.5 + arc)
    right = (s >= straight * 1.5 + arc) & (s < straight * 1.5 + 2 * arc)
    top_last = ~(top_first | left | bottom | right)
    center[top_first] = np.column_stack((-s[top_first], np.full(top_first.sum(), radius)))
    center[top_last] = np.column_stack((perimeter - s[top_last], np.full(top_last.sum(), radius)))
    tangent[top_first | top_last] = [-1, 0]
    distance = s[bottom] - (straight / 2 + arc)
    center[bottom] = np.column_stack((-straight / 2 + distance, np.full(bottom.sum(), -radius)))
    tangent[bottom] = [1, 0]
    names[bottom] = "bottom_straight"
    for mask, start, x, theta0, name in (
        (left, straight / 2, -straight / 2, np.pi / 2, "left_bend"),
        (right, straight * 1.5 + arc, straight / 2, -np.pi / 2, "right_bend"),
    ):
        local[mask] = (s[mask] - start) / arc
        theta = theta0 + np.pi * local[mask]
        center[mask] = np.column_stack((x + radius * np.cos(theta), radius * np.sin(theta)))
        tangent[mask] = np.column_stack((-np.sin(theta), np.cos(theta)))
        curvature[mask] = 1 / radius
        names[mask] = name
    normal = np.column_stack((tangent[:, 1], -tangent[:, 0]))
    return center, normal, curvature, local, left | right, names.tolist()


def sample_path(config: GeometryConfig) -> PathFrame:
    if config.shape == "racetrack":
        radius = config.radius_um * 1e-6
        straight = config.straight_length_um * 1e-6
        arc = np.pi * radius
        perimeter = 2 * arc + 2 * straight
        grid = np.linspace(0, perimeter, config.samples, endpoint=False)
        joins = (
            np.array(
                [straight / 2, straight / 2 + arc, straight * 1.5 + arc, straight * 1.5 + 2 * arc]
            )
            % perimeter
        )
        merged = np.sort(np.concatenate((grid, joins)))
        s = merged[np.r_[True, np.diff(merged) > perimeter * 1e-12]]
        center, normal, curvature, local, curved, names = racetrack_frame(config, s)
        return PathFrame(
            s, center, normal, curvature, s, perimeter, local, curved, names, "upper_midpoint"
        )
    b = config.radius_um * 1e-6
    a = b * config.axis_ratio
    m = 1 - (b / a) ** 2
    perimeter = ellipse_perimeter_m(config)
    if (
        config.width_mode in ("segment_sine", "coupling_smooth")
        or config.sampling_mode == "arclength"
    ):
        s = np.linspace(0, perimeter, config.samples, endpoint=False)
        if config.width_mode == "coupling_smooth":
            # Include plateau ends explicitly so polygon sampling cannot erase them.
            edge = config.coupling_length_um * 1e-6 / 2
            joins = [edge, perimeter / 2 - edge, perimeter / 2 + edge, perimeter - edge]
            merged = np.sort(np.r_[s, joins])
            s = merged[np.r_[True, np.diff(merged) > perimeter * 1e-12]]
        beta_grid = np.linspace(0, 2 * np.pi, max(4097, config.samples * 8 + 1))
        beta = np.interp(s, a * ellipeinc(beta_grid, m), beta_grid)
        for _ in range(3):
            beta -= (a * ellipeinc(beta, m) - s) / (a * np.sqrt(1 - m * np.sin(beta) ** 2))
        theta = beta + np.pi / 2
        local = np.mod(2 * s / perimeter, 1)
        origin = "upper_midpoint"
    else:
        theta = np.linspace(0, 2 * np.pi, config.samples, endpoint=False)
        s = a * (ellipeinc(theta - np.pi / 2, m) + ellipe(m))
        local = np.zeros_like(theta)
        origin = "positive_x"
    center = np.column_stack((a * np.cos(theta), b * np.sin(theta)))
    speed = np.sqrt(a * a * np.sin(theta) ** 2 + b * b * np.cos(theta) ** 2)
    normal = np.column_stack((b * np.cos(theta), a * np.sin(theta))) / speed[:, None]
    curvature = a * b / speed**3
    names = ["left_half" if x < 0 else "right_half" for x in center[:, 0]]
    return PathFrame(
        theta,
        center,
        normal,
        curvature,
        s,
        perimeter,
        local,
        np.ones(len(theta), dtype=bool),
        names,
        origin,
    )


def sample_width(config: GeometryConfig, frame: PathFrame) -> np.ndarray:
    if config.width_mode == "coupling_smooth":
        increment = smooth_bend_increment(config, frame.segment_u)
    elif config.width_mode == "segment_sine":
        increment = np.where(
            frame.curved, np.abs(np.sin(np.pi * frame.segment_u)) ** (2 * config.shape_factor), 0
        )
    elif config.width_mode == "legacy_theta":
        increment = np.abs(np.cos(frame.parameter)) ** (2 * config.shape_factor)
    else:
        increment = np.zeros(len(frame.parameter))
    return (config.width_nm + config.delta_width_nm * increment) * 1e-9


def smooth_bend_increment(config: GeometryConfig, local: np.ndarray) -> np.ndarray:
    """C1 bump between finite, constant-width upper/lower coupling plateaus."""
    edge = config.coupling_length_um * 1e-6 / ellipse_perimeter_m(config)
    t = (local - edge) / (1 - 2 * edge)
    return np.where(
        (t > 0) & (t < 1),
        np.sin(np.pi * np.clip(t, 0, 1)) ** (2 * config.shape_factor),
        0.0,
    )
