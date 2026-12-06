import pytest

from ringforge.config import atomic_write, config_hash, default_config, load_config
from ringforge.models import GeometryConfig, ProjectConfig
from ringforge.storage import ConflictError, ProjectStore


def test_default_optical_band_is_c_band():
    optical = default_config().optical
    assert optical.band == "C-band"
    assert optical.wavelength_start_nm == 1530
    assert optical.wavelength_stop_nm == 1565
    assert optical.wavelength_center_nm == 1550
    assert optical.polarization == "TE0"


@pytest.mark.parametrize(
    "key,value",
    [
        ("silicon_thickness_nm", -1),
        ("etch_depth_nm", 221),
        ("sidewall_angle_deg", 91),
        ("box_thickness_nm", 0),
        ("silicon_thickness_nm", float("nan")),
        ("core_material", "x" * 121),
    ],
)
def test_bad_process_inputs_rejected(project, key, value):
    data = project.input_dict()
    data["process"][key] = value
    with pytest.raises(ValueError):
        ProjectConfig.model_validate(data)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"samples": 129},
        {"samples": 128.5},
        {"gap_nm": 0},
        {"radius_um": float("inf")},
        {"axis_ratio": 1.2},
        {"shape": "ellipse", "delta_width_nm": 100},
    ],
)
def test_bad_geometry_inputs_rejected(kwargs):
    with pytest.raises(ValueError):
        GeometryConfig(**kwargs)


def test_unknown_fields_and_computed_inputs_rejected(project):
    data = project.input_dict()
    data["process"]["slab_thickness_nm"] = 90
    with pytest.raises(ValueError):
        ProjectConfig.model_validate(data)
    assert ProjectConfig.model_validate(project.input_dict()) == project


def test_optical_band_order_and_strip_consistency(project):
    data = project.input_dict()
    data["optical"]["wavelength_center_nm"] = 1500
    with pytest.raises(ValueError):
        ProjectConfig.model_validate(data)
    data = project.input_dict()
    data["process"]["waveguide_type"] = "strip"
    with pytest.raises(ValueError):
        ProjectConfig.model_validate(data)


def test_save_restore_atomicity_and_conflict(tmp_path, project):
    store = ProjectStore(tmp_path)
    revision = config_hash(store.current())
    data = project.input_dict()
    data["geometry"]["radius_um"] = 9
    changed = ProjectConfig.model_validate(data)
    store.save(changed, revision)
    assert ProjectStore(tmp_path).current().geometry.radius_um == 9
    assert load_config(store.config_path).input_dict() == changed.input_dict()
    assert not list(store.state.glob(".pending-*"))
    with pytest.raises(ConflictError):
        store.save(project, revision)
    assert store.current().geometry.radius_um == 9


def test_invalid_geometry_never_persisted(tmp_path, project):
    data = project.input_dict()
    data["geometry"].update(radius_um=1, width_nm=5000)
    store = ProjectStore(tmp_path)
    with pytest.raises(ValueError):
        store.save(ProjectConfig.model_validate(data), config_hash(project))
    assert not store.config_path.exists()


def test_snapshot_is_immutable_and_deduplicated(tmp_path, project):
    store = ProjectStore(tmp_path)
    one = store.snapshot(project)
    assert store.snapshot(default_config()) == one
    assert len(store.designs()) == 1
    saved = store.design(one)
    assert saved["config"] == project.input_dict()
    assert saved["geometry"]["coordinate_unit"] == "m"
    assert store.design("does-not-exist") is None


def test_atomic_write_preserves_exact_newlines(tmp_path):
    path = tmp_path / "raw.csv"
    atomic_write(path, "a,b\r\n1,2\r\n")
    assert path.read_bytes() == b"a,b\r\n1,2\r\n"
