import math

import numpy as np
import pytest
from shapely.geometry import Polygon

from ringforge.geometry import GeometryError, apply_process_bias, generate_geometry
from ringforge.models import GeometryConfig, ProjectConfig


def test_circle_matches_analytic_perimeter_and_area():
    result = generate_geometry(GeometryConfig(radius_um=8, width_nm=450))
    assert result["coordinate_unit"] == "m"
    assert result["metrics"]["perimeter_um"] == pytest.approx(2 * math.pi * 8, rel=3e-5)
    assert result["metrics"]["area_um2"] == pytest.approx(2 * math.pi * 8 * 0.45, rel=3e-5)
    assert result["metrics"]["min_gap_nm"] == pytest.approx(180)
    assert np.linalg.norm(result["centerline"][0]) == pytest.approx(8e-6)


def test_ellipse_curvature_and_bounds():
    result = generate_geometry(GeometryConfig(shape="ellipse", radius_um=8, axis_ratio=1.5))
    a = np.asarray(result["centerline"]) * 1e6
    assert a[:, 0].max() == pytest.approx(12)
    assert a[:, 1].max() == pytest.approx(8)
    assert result["metrics"]["min_curvature_radius_um"] == pytest.approx(8 * 8 / 12)
    assert result["metrics"]["min_gap_nm"] == pytest.approx(180)


def test_modulated_width_keeps_coupling_width_and_normal_offsets():
    result = generate_geometry(
        GeometryConfig(shape="width_modulated", axis_ratio=1.3, delta_width_nm=350, shape_factor=2)
    )
    widths = np.asarray(result["width_profile_m"])
    assert widths[0] == pytest.approx(800e-9)
    assert widths[128] == pytest.approx(450e-9)
    delta = np.asarray(result["outer_boundary"]) - np.asarray(result["inner_boundary"])
    np.testing.assert_allclose(np.linalg.norm(delta, axis=1), widths, rtol=1e-12)


def test_solver_halves_cover_annulus_without_area_overlap():
    result = generate_geometry(GeometryConfig(shape="width_modulated", delta_width_nm=300))
    halves = [Polygon(np.asarray(p) * 1e6) for p in result["ring_polygons"]]
    assert all(p.is_valid for p in halves)
    assert halves[0].intersection(halves[1]).area < 1e-10
    assert sum(p.area for p in halves) == pytest.approx(result["metrics"]["area_um2"])


@pytest.mark.parametrize(
    "options",
    [
        {"radius_um": 1, "width_nm": 5000},
        {"shape": "ellipse", "radius_um": 1, "axis_ratio": 5, "width_nm": 1000},
        {"shape": "width_modulated", "radius_um": 1, "delta_width_nm": 5000},
    ],
)
def test_invalid_boundaries_rejected(options):
    with pytest.raises(GeometryError):
        generate_geometry(GeometryConfig(**options))


def test_fifty_valid_geometries_and_sampling_convergence():
    rng = np.random.default_rng(18)
    for _ in range(50):
        config = GeometryConfig(
            shape="width_modulated",
            radius_um=float(rng.uniform(5, 12)),
            axis_ratio=float(rng.uniform(1, 1.6)),
            width_nm=float(rng.uniform(350, 550)),
            delta_width_nm=float(rng.uniform(0, 400)),
        )
        result = generate_geometry(config)
        assert all(row["status"] == "pass" for row in result["validation"][:3])
        fine = generate_geometry(config.model_copy(update={"samples": 1024}))
        assert fine["metrics"]["perimeter_um"] == pytest.approx(
            result["metrics"]["perimeter_um"], rel=3e-5
        )


def test_process_bias_preserves_nominal_and_consistent_gap(project):
    data = project.input_dict()
    data["variation"].update(cd_bias_nm=10, etch_bias_nm=2, silicon_bias_nm=-1, gap_bias_nm=3)
    nominal = ProjectConfig.model_validate(data)
    actual = apply_process_bias(nominal)
    assert nominal.geometry.width_nm == 450
    assert nominal.geometry.gap_nm == 180
    assert actual.geometry.width_nm == 460
    assert actual.geometry.bus_width_nm == 460
    assert actual.geometry.gap_nm == 173
    assert actual.process.slab_thickness_nm == 87
    assert generate_geometry(actual.geometry)["metrics"]["min_gap_nm"] == pytest.approx(173)


def test_bias_that_closes_gap_is_rejected(project):
    data = project.input_dict()
    data["variation"]["cd_bias_nm"] = 200
    with pytest.raises(ValueError):
        apply_process_bias(ProjectConfig.model_validate(data))
