import json

import numpy as np
import pytest
from shapely.geometry import Polygon

from ringforge.config import config_hash, default_config
from ringforge.geometry import generate_geometry, generate_width_profile
from ringforge.jobs import JobStore
from ringforge.models import GeometryConfig
from ringforge.paths import sample_path
from ringforge.width_designs import WidthLhsSpec, generate_width_designs, maximum_width_slope


@pytest.mark.parametrize("shape,ratio", [("circle", 1), ("ellipse", 1.3)])
def test_fixed_plateaus_extrema_continuity_and_sampling(shape, ratio):
    config = GeometryConfig(
        shape=shape,
        axis_ratio=ratio,
        width_mode="coupling_smooth",
        width_nm=550,
        delta_width_nm=300,
        shape_factor=1.5,
        coupling_length_um=1.3,
    )
    frame = sample_path(config)
    geometry = generate_geometry(config)
    widths = np.asarray(geometry["width_profile_m"]) * 1e9
    s = frame.arclength_m * 1e6
    perimeter = frame.perimeter_m * 1e6
    distance = np.minimum(np.mod(s, perimeter / 2), perimeter / 2 - np.mod(s, perimeter / 2))
    np.testing.assert_allclose(widths[distance <= 0.65 + 1e-10], 550, atol=1e-10)
    assert widths.min() == pytest.approx(550)
    assert widths.max() == pytest.approx(850)
    for join in (0.65, perimeter / 2 - 0.65, perimeter / 2 + 0.65, perimeter - 0.65):
        assert np.min(np.abs(s - join)) < 1e-9
    np.testing.assert_allclose(generate_width_profile(config, frame.parameter) * 1e9, widths)
    # The public width function joins the closed seam with a constant plateau.
    np.testing.assert_allclose(
        generate_width_profile(config, np.array([np.pi / 2 - 1e-7, np.pi / 2 + 1e-7])),
        [550e-9, 550e-9],
    )
    halves = [Polygon(np.asarray(p) * 1e6) for p in geometry["ring_polygons"]]
    assert halves[0].intersection(halves[1]).area < 1e-9
    assert sum(p.area for p in halves) == pytest.approx(geometry["metrics"]["area_um2"])
    assert geometry["metrics"]["min_gap_nm"] == pytest.approx(180)
    assert geometry["ports"]["through"][1] == pytest.approx(
        -(8e-6 + 550e-9 / 2 + 180e-9 + 450e-9 / 2)
    )
    dense = np.linspace(0, 2 * np.pi, 100001)
    width = generate_width_profile(config, dense) * 1e9
    # Ellipse ds/dtheta is nonconstant; numerical gradient must use true arclength.
    from scipy.special import ellipeinc

    a = config.radius_um * config.axis_ratio
    arc = a * ellipeinc(dense - np.pi / 2, 1 - config.axis_ratio**-2)
    numeric = np.max(np.abs(np.diff(width) / np.diff(arc)))
    assert maximum_width_slope(config) == pytest.approx(numeric, rel=1e-5)


def test_lhs_stratification_reproducibility_and_frozen_baseline():
    base = default_config()
    before = base.input_dict()
    spec = WidthLhsSpec(count=32)
    entries, recipe = generate_width_designs(base, spec)
    repeated, again = generate_width_designs(base, spec)
    unit = np.asarray(recipe["sampling"]["unit_samples"])
    for column in unit.T:
        np.testing.assert_array_equal(np.sort(np.floor(column * 32)), np.arange(32))
    assert recipe == again
    assert [config_hash(c) for c, _ in entries] == [config_hash(c) for c, _ in repeated]
    assert len(set(config_hash(c) for c, _ in entries)) == 32
    assert base.input_dict() == before
    for candidate, _ in entries:
        assert candidate.geometry.width_nm == 550
        assert 650 <= candidate.geometry.width_nm + candidate.geometry.delta_width_nm <= 850
        assert candidate.process == base.process
        assert candidate.simulation == base.simulation
        assert candidate.geometry.bus_width_nm == base.geometry.bus_width_nm
        assert candidate.geometry.gap_nm == base.geometry.gap_nm
    _, different = generate_width_designs(base, spec.model_copy(update={"seed": spec.seed + 1}))
    assert recipe["sampling"]["unit_samples"] != different["sampling"]["unit_samples"]


def test_fixed_dimension_and_invalid_batch_rejection():
    base = default_config()
    _, recipe = generate_width_designs(base, WidthLhsSpec(count=4, shape_factor_max=1))
    assert recipe["sampling"]["parameter_names"] == ["maximum_width_nm"]
    for model in recipe["models"]:
        assert model["config"]["geometry"]["shape_factor"] == 1
    with pytest.raises(ValueError, match="非零范围"):
        WidthLhsSpec(maximum_width_max_nm=650, shape_factor_max=1)
    with pytest.raises(ValueError, match="下限大于"):
        WidthLhsSpec(coupling_width_nm=700)
    with pytest.raises(ValueError, match="model_0001.*最大线宽变化率"):
        generate_width_designs(base, WidthLhsSpec(count=4, max_slope_nm_per_um=1))
    with pytest.raises(ValueError, match="半环周长"):
        generate_width_designs(base, WidthLhsSpec(count=4, coupling_length_um=30))
    data = base.input_dict()
    data["variation"]["cd_bias_nm"] = 1
    from ringforge.models import ProjectConfig

    with pytest.raises(ValueError, match="扰动归零"):
        generate_width_designs(ProjectConfig.model_validate(data), WidthLhsSpec(count=4))
    assert "coupling_length_um" not in base.input_dict()["geometry"]


def test_archive_contains_preview_and_only_pending_jobs(tmp_path):
    store = JobStore(tmp_path / "workspace")
    entries, recipe = generate_width_designs(default_config(), WidthLhsSpec(count=2))
    ids = store.enqueue_many(entries, recipe=recipe, batch_name="lhs")
    assert len(ids) == 2
    for i, identifier in enumerate(ids):
        folder = store.result_folder(identifier)
        assert folder.name == "nominal"
        assert store.get(identifier)["status"] == "pending"
        saved = json.loads((folder / "requested_config.json").read_text("utf-8"))
        assert saved == entries[i][0].input_dict()
        assert json.loads((folder.parent / "design.json").read_text("utf-8")) == recipe["models"][i]
        widths = np.loadtxt(folder.parent / "width_profile.csv", delimiter=",", skiprows=1)
        assert widths[:, 1].min() == pytest.approx(550)
        assert widths[-1, 1] == widths[0, 1]
        assert (folder.parent / "geometry.svg").read_bytes().startswith(b"<?xml")
        assert (folder.parent / "width_profile.svg").read_bytes().startswith(b"<?xml")
    scan = json.loads((store.result_folder(ids[0]).parent.parent / "scan.json").read_text("utf-8"))
    assert scan == json.loads(json.dumps(recipe))
