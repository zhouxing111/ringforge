import csv
import json
import sqlite3
from collections import Counter
from itertools import combinations, product

import pytest
from pydantic import ValidationError

from ringforge.benchmarks import pilot_config
from ringforge.config import config_hash, default_config
from ringforge.experiments import (
    OrthogonalSpec,
    check_orthogonality,
    export_orthogonal_batch,
    generate_orthogonal_batch,
    l25_indices,
    orthogonal_baselines,
)
from ringforge.jobs import JobStore
from ringforge.models import FACTOR_KEYS, ProjectConfig


def test_l25_balances_every_level_and_every_ordered_pair():
    matrix = l25_indices()
    assert len(set(matrix)) == 25
    for column in range(4):
        assert Counter(row[column] for row in matrix) == {level: 5 for level in range(5)}
    for first, second in combinations(range(4), 2):
        assert Counter((row[first], row[second]) for row in matrix) == dict.fromkeys(
            product(range(5), repeat=2), 1
        )
    assert matrix[12] == (2, 2, 2, 2)
    broken = [list(row) for row in matrix]
    broken[-1][3], broken[-2][3] = broken[-2][3], broken[-1][3]
    with pytest.raises(ValueError, match="二因素"):
        check_orthogonality(broken)


def test_default_offsets_are_nm_and_independent_design_parameters():
    base = default_config()
    batch = generate_orthogonal_batch({"CURRENT": base})
    assert len(batch.cases) == 25
    assert batch.cases[0].config.experiment.row == 13
    assert batch.cases[0].config.geometry == base.geometry
    assert {round(case.config.geometry.radius_um, 6) for case in batch.cases} == {
        7.995,
        7.997,
        8,
        8.003,
        8.005,
    }
    assert {case.config.geometry.gap_nm for case in batch.cases} == {175, 177, 180, 183, 185}
    assert {case.config.geometry.width_nm for case in batch.cases} == {445, 447, 450, 453, 455}
    assert {case.config.process.etch_depth_nm for case in batch.cases} == {125, 127, 130, 133, 135}
    assert {case.config.process.slab_thickness_nm for case in batch.cases} == {85, 87, 90, 93, 95}
    for case in batch.cases:
        assert case.config.geometry.bus_width_nm == 450
        assert case.metrics["min_gap_nm"] == pytest.approx(case.config.geometry.gap_nm, abs=1e-8)
        assert case.config.process.silicon_thickness_nm == 220
        assert case.config.optical.wavelength_center_nm == 1550
        assert case.config.experiment.baseline_hash == config_hash(base)
        assert all(value == 0 for value in case.config.variation.model_dump().values())
    assert base.experiment is None and base.geometry.radius_um == 8


@pytest.mark.parametrize("identifier", ["D02", "D04", "D06"])
def test_varying_width_geometry_keeps_profile_amplitude_and_shape(identifier):
    base = pilot_config(identifier)
    batch = generate_orthogonal_batch({identifier: base})
    for case in batch.cases:
        assert case.config.geometry.shape == base.geometry.shape
        assert case.config.geometry.axis_ratio == base.geometry.axis_ratio
        assert case.config.geometry.straight_length_um == base.geometry.straight_length_um
        assert case.config.geometry.delta_width_nm == 300
        assert case.metrics["width_max_nm"] == pytest.approx(case.config.geometry.width_nm + 300)


def test_custom_levels_and_width_scope_have_no_hidden_cd_coupling():
    levels = {key: (-10, -6, 0, 6, 10) for key in FACTOR_KEYS}
    levels["etch"] = (-4, -2, 0, 2, 4)
    spec = OrthogonalSpec(levels_nm=levels, width_scope="ring_and_bus")
    batch = generate_orthogonal_batch({"CURRENT": default_config()}, spec)
    for case in batch.cases:
        trace = case.config.experiment
        assert case.config.geometry.bus_width_nm == 450 + trace.offsets_nm["width"]
        assert case.metrics["min_gap_nm"] == pytest.approx(180 + trace.offsets_nm["gap"])
        assert case.config.process.slab_thickness_nm == 90 - trace.offsets_nm["etch"]


@pytest.mark.parametrize(
    "levels",
    [
        (-5, -3, 0, 3, 3),
        (-5, -3, 1, 3, 5),
        (-5, -3, 0, 5, 3),
        (-5, 0, 3, 5),
        (-5, -3, 0, 3, float("nan")),
    ],
)
def test_invalid_level_recipes_are_rejected(levels):
    with pytest.raises(ValidationError):
        OrthogonalSpec(levels_nm={key: levels for key in FACTOR_KEYS})


def test_existing_manufacturing_bias_and_invalid_physics_do_not_silently_drop_rows():
    data = default_config().input_dict()
    data["variation"]["cd_bias_nm"] = 3
    with pytest.raises(ValueError, match="清零"):
        generate_orthogonal_batch({"CURRENT": ProjectConfig.model_validate(data)})
    data = default_config().input_dict()
    data["geometry"]["width_nm"] = 100
    with pytest.raises(ValueError, match="CURRENT / L25-"):
        generate_orthogonal_batch({"CURRENT": ProjectConfig.model_validate(data)})


def test_six_shapes_generate_150_cases_and_retain_each_nominal_radius():
    bases = orthogonal_baselines(default_config(), pilot=True)
    batch = generate_orthogonal_batch(bases)
    assert len(batch.cases) == 150
    assert Counter(case.config.experiment.design_id for case in batch.cases) == dict.fromkeys(
        bases, 25
    )
    assert all(not any(case.config.experiment.offsets_nm.values()) for case in batch.cases[:6])
    for name, base in bases.items():
        assert base.geometry.radius_um == pilot_config(name).geometry.radius_um
        assert {
            case.config.experiment.row
            for case in batch.cases
            if case.config.experiment.design_id == name
        } == set(range(1, 26))


def test_seeded_order_and_case_numbers_are_reproducible():
    spec = OrthogonalSpec(random_seed=42, nominal_first=False)
    first = generate_orthogonal_batch({"CURRENT": default_config()}, spec, batch_id="a" * 32)
    second = generate_orthogonal_batch({"CURRENT": default_config()}, spec, batch_id="a" * 32)
    assert [case.config.experiment.row for case in first.cases] == [
        case.config.experiment.row for case in second.cases
    ]
    assert [case.config.experiment.row for case in first.cases] != list(range(1, 26))
    assert [config_hash(case.config) for case in first.cases] == [
        config_hash(case.config) for case in second.cases
    ]


def test_export_roundtrips_trace_csv_coordinates_and_refuses_overwrite(tmp_path):
    batch = generate_orthogonal_batch({"CURRENT": default_config()})
    destination = tmp_path / "export"
    manifest = export_orthogonal_batch(batch, destination)
    assert manifest["case_count"] == 25 and manifest["solver_executed"] is False
    with (destination / "conditions.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 25
    assert rows[0]["case_id"] == "L25-13"
    nominal = destination / "CURRENT/L25-13/config.json"
    config = ProjectConfig.model_validate_json(nominal.read_text("utf-8"))
    assert not any(config.experiment.offsets_nm.values())
    assert len(list(destination.glob("CURRENT/L25-*/geometry.json"))) == 25
    assert not list(destination.rglob("*.fsp"))
    with pytest.raises(ValueError, match="覆盖"):
        export_orthogonal_batch(batch, destination)
    changed = config.input_dict()
    changed["geometry"]["radius_um"] += 0.01
    with pytest.raises(ValueError, match="正交记录"):
        ProjectConfig.model_validate(changed)


def test_atomic_enqueue_preserves_experiment_and_execution_order(tmp_path):
    store = JobStore(tmp_path)
    batch = generate_orthogonal_batch({"CURRENT": default_config()}, OrthogonalSpec(random_seed=13))
    identifiers = store.enqueue_many([(case.config, case.label) for case in batch.cases])
    rows = store.rows()
    assert [row["id"] for row in rows] == identifiers
    assert [
        json.loads(row["config_json"])["experiment"]["execution_order"] for row in rows
    ] == list(range(1, 26))
    assert json.loads(rows[0]["config_json"])["experiment"]["row"] == 13
    invalid = default_config()
    invalid.geometry.radius_um = 0.5
    with pytest.raises(ValueError):
        store.enqueue_many([(default_config(), "valid"), (invalid, "invalid")])
    assert len(store.rows()) == 25


def test_database_insert_failure_rolls_back_the_entire_batch(tmp_path):
    store = JobStore(tmp_path)
    store.enqueue(default_config(), "existing")
    with store.connect() as db:
        db.execute(
            "CREATE TRIGGER refuse_bad BEFORE INSERT ON jobs WHEN NEW.label='bad' BEGIN SELECT RAISE(ABORT, 'test rollback'); END"
        )
    with pytest.raises(sqlite3.IntegrityError):
        store.enqueue_many([(default_config(), "valid"), (default_config(), "bad")])
    assert [row["label"] for row in store.rows()] == ["existing"]
