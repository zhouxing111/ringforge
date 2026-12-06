import json
import math

import numpy as np
import pytest
from shapely.geometry import Polygon

from ringforge.benchmarks import export_pilot, pilot_config, pilot_manifest
from ringforge.geometry import apply_process_bias, generate_geometry, generate_width_profile
from ringforge.models import ProjectConfig
from ringforge.paths import sample_path


@pytest.mark.parametrize("design_id", ["D01", "D02", "D03", "D04", "D05", "D06"])
def test_frozen_pilot_geometry_matches_experiment(design_id):
    config = pilot_config(design_id)
    geometry = generate_geometry(config.geometry)
    metrics = geometry["metrics"]
    assert config.optical.band == "C-band"
    assert (
        config.optical.wavelength_start_nm,
        config.optical.wavelength_stop_nm,
        config.optical.wavelength_center_nm,
    ) == (1530, 1565, 1550)
    assert config.process.silicon_thickness_nm == 220
    assert config.process.etch_depth_nm == 130
    assert config.process.slab_thickness_nm == 90
    assert config.source_reference.endswith("/" + design_id)
    assert metrics["analytic_perimeter_um"] == pytest.approx(16 * math.pi, abs=1e-10)
    assert metrics["discretization_length_error_um"] < 0.0002
    assert metrics["width_min_nm"] == pytest.approx(450)
    assert metrics["width_max_nm"] == pytest.approx(750 if int(design_id[1:]) % 2 == 0 else 450)
    assert metrics["min_gap_nm"] == pytest.approx(180)
    assert all(row["status"] == "pass" for row in geometry["validation"][:3])
    halves = [Polygon(np.asarray(poly) * 1e6) for poly in geometry["ring_polygons"]]
    assert all(poly.is_valid for poly in halves)
    assert halves[0].intersection(halves[1]).area < 1e-9


@pytest.mark.parametrize("first,second", [("D01", "D02"), ("D03", "D04"), ("D05", "D06")])
def test_factorial_pairs_have_identical_sampled_centrelines(first, second):
    uniform = generate_geometry(pilot_config(first).geometry)
    varied = generate_geometry(pilot_config(second).geometry)
    np.testing.assert_array_equal(uniform["centerline"], varied["centerline"])
    np.testing.assert_array_equal(uniform["arclength_m"], varied["arclength_m"])


@pytest.mark.parametrize("design_id", ["D02", "D04", "D06"])
def test_nonuniform_width_is_sine_of_segment_arclength(design_id):
    config = pilot_config(design_id).geometry
    frame = sample_path(config)
    width = generate_width_profile(config, frame.parameter)
    expected = (450 + 300 * np.where(frame.curved, np.sin(np.pi * frame.segment_u) ** 4, 0)) * 1e-9
    np.testing.assert_allclose(width, expected, rtol=2e-12, atol=1e-20)
    geometry = generate_geometry(config)
    np.testing.assert_allclose(geometry["width_profile_m"], expected, rtol=2e-12, atol=1e-20)
    if design_id == "D04":
        steps = np.diff(frame.arclength_m)
        np.testing.assert_allclose(steps, frame.perimeter_m / config.samples, rtol=1e-10)


def test_racetrack_straights_stay_narrow_and_all_joins_are_sampled():
    config = pilot_config("D06").geometry
    frame = sample_path(config)
    geometry = generate_geometry(config)
    width = np.asarray(geometry["width_profile_m"])
    np.testing.assert_allclose(width[~frame.curved], 450e-9, atol=1e-20)
    radius, straight = config.radius_um * 1e-6, config.straight_length_um * 1e-6
    for join in (
        straight / 2,
        straight / 2 + math.pi * radius,
        1.5 * straight + math.pi * radius,
        1.5 * straight + 2 * math.pi * radius,
    ):
        index = np.argmin(abs(frame.arclength_m - join))
        assert abs(frame.arclength_m[index] - join) < 1e-16
        assert width[index] == pytest.approx(450e-9)
    assert len(frame.center) > config.samples


def test_all_42_corners_preserve_positions_and_actual_process_relations():
    manifest = pilot_manifest()
    for case in manifest["designs"]:
        nominal = pilot_config(case["id"])
        nominal_geometry = generate_geometry(nominal.geometry)
        for corner in manifest["corners"]:
            data = nominal.input_dict()
            data["variation"].update(corner["variation"])
            project = ProjectConfig.model_validate(data)
            actual = apply_process_bias(project)
            geometry = generate_geometry(actual.geometry)
            np.testing.assert_allclose(
                geometry["centerline"], nominal_geometry["centerline"], atol=1e-20
            )
            # Symmetric total-CD bias leaves both bus centrelines at their nominal positions.
            for before, after in zip(nominal_geometry["bus_polygons"], geometry["bus_polygons"]):
                assert np.mean(np.asarray(before)[:, 1]) == pytest.approx(
                    np.mean(np.asarray(after)[:, 1]), abs=1e-18
                )
            assert geometry["metrics"]["min_gap_nm"] == pytest.approx(
                180 - corner["variation"]["cd_bias_nm"]
            )
            assert (
                actual.process.slab_thickness_nm
                == 90 + corner["variation"]["silicon_bias_nm"] - corner["variation"]["etch_bias_nm"]
            )
            assert actual.optical.wavelength_center_nm == 1550


def test_pilot_export_has_42_geometry_cases_and_no_simulated_results(tmp_path):
    target = tmp_path / "pilot"
    report = export_pilot(target)
    assert report["geometry_case_count"] == 42
    assert report["solver_executed"] is False
    assert report["fdtd_validated"] is False
    assert len(list(target.glob("D*/P*/config.json"))) == 42
    assert len(list(target.glob("D*/P*/geometry.json"))) == 42
    assert len(list(target.glob("D*/P00*/geometry.svg"))) == 6
    assert len(list(target.glob("D*/P00*/width.svg"))) == 6
    assert not list(target.rglob("spectrum.csv"))
    assert (
        json.loads((target / "manifest.json").read_text(encoding="utf-8"))["geometry_case_count"]
        == 42
    )
    before = (target / "manifest.json").read_bytes()
    with pytest.raises(ValueError, match="避免覆盖"):
        export_pilot(target)
    assert (target / "manifest.json").read_bytes() == before
