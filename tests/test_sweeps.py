import json

import pytest

from ringforge.config import default_config
from ringforge.datasets import DatasetCatalog
from ringforge.jobs import JobStore
from ringforge.sweeps import generate_model_families, range_values, sweep_size


def test_decimal_steps_and_inclusive_endpoint():
    assert range_values("0", ".3", ".1") == [0, 0.1, 0.2, 0.3]
    assert range_values(5, -5, -2.5) == [5, 2.5, 0, -2.5, -5]
    assert range_values(0, 1, 0.3) == [0, 0.3, 0.6, 0.9]
    for args in ((0, 1, 0), (0, 1, -1), (0, float("nan"), 1)):
        with pytest.raises(ValueError):
            range_values(*args)


def test_model_tolerance_families_are_grouped_and_nominal_is_unique():
    base = default_config()
    axes = [{"parameter": "geometry.radius_um", "start": 8, "stop": 9, "step": 1}]
    errors = {"gap": {"start": -5, "stop": 5, "step": 5}}
    entries, recipe = generate_model_families(base, axes, errors)
    assert sweep_size(axes, errors, "cartesian")[:2] == (2, 3)
    assert len(entries) == 6
    assert [c.geometry.gap_nm for c, _ in entries] == [180, 175, 185] * 2
    assert [c.geometry.radius_um for c, _ in entries] == [8] * 3 + [9] * 3
    assert recipe["conditions"][0]["case_id"] == "nominal"
    assert recipe["conditions"][3]["model_id"] == "model_0002"
    assert base.geometry.radius_um == 8


def test_l25_uses_configured_five_levels_for_each_model():
    errors = {
        key: {"start": -4, "stop": 4, "step": 2} for key in ("radius", "gap", "width", "etch")
    }
    entries, recipe = generate_model_families(default_config(), [], errors, "l25")
    assert recipe["count"] == 25
    assert sum(c["case_id"] == "nominal" for c in recipe["conditions"]) == 1
    assert {c.experiment.offsets_nm["radius"] for c, _ in entries} == {-4, -2, 0, 2, 4}
    errors["radius"]["step"] = 1
    with pytest.raises(ValueError):
        sweep_size([], errors, "l25")


def test_archive_is_separate_from_queue_and_preserves_model_configs(tmp_path):
    store = JobStore(tmp_path / "workspace")
    entries, recipe = generate_model_families(
        default_config(), [], {"width": {"start": -5, "stop": 5, "step": 5}}
    )
    ids = store.enqueue_many(
        entries, recipe=recipe, data_root=tmp_path / "external", batch_name="ring"
    )
    folder = store.result_folder(ids[0])
    assert folder.name == "nominal" and folder.parent.name == "model_0001"
    assert (
        json.loads((folder.parent / "nominal_config.json").read_text("utf-8"))["geometry"][
            "width_nm"
        ]
        == 450
    )
    assert len(list(folder.parent.iterdir())) == 4  # nominal config + 3 cases
    store.remove_from_queue(ids[:2])
    assert len(store.rows()) == 1 and len(store.rows(include_hidden=True)) == 3
    assert store.get(ids[0])["status"] == "cancelled"
    assert store.claim(ids[0]) is None
    assert (folder / "requested_config.json").exists()
    assert json.loads((folder / "job.json").read_text("utf-8"))["queue_hidden"] == 1
    store.claim(ids[2])
    with pytest.raises(ValueError):
        store.remove_from_queue(ids)
    assert len(store.rows()) == 1


def test_completed_external_result_remains_in_analysis_after_queue_clear(tmp_path):
    store = JobStore(tmp_path / "workspace")
    ids = store.enqueue_many([(default_config(), "example")], data_root=tmp_path / "external")
    folder = store.result_folder(ids[0])
    (folder / "spectrum.csv").write_text(
        "wavelength_nm,through_T,drop_forward_T\n"
        + "\n".join(f"{1530 + i},0.8,0.2" for i in range(10)),
        encoding="utf-8",
    )
    store.claim(ids[0])
    for old, new in (
        ("preparing", "running"),
        ("running", "exporting"),
        ("exporting", "succeeded"),
    ):
        store.transition(ids[0], old, new, output_dir=str(folder))
    store.remove_from_queue(ids)
    catalog = DatasetCatalog(store.workspace)
    assert len(catalog.datasets) == 1 and not catalog.errors
