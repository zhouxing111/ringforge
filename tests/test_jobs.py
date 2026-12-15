"""Contract tests use a recording API, never a commercial solver or fake user results."""

import io
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from ringforge.config import config_hash, default_config
from ringforge.jobs import JobStore, StationSettings
from ringforge.models import ProjectConfig
from ringforge.solver_worker import (
    TemplateRunner,
    run_batch,
    serve,
    solver_run_directory,
    workstation_lease,
)


class RecordingFDTD:
    def __init__(self, **kwargs):
        self.calls, self.named, self.current = [], {}, {}
        self.runs, self.closed, self.fail_run = 0, False, False
        self.negative_drop = True
        self.objects = {}
        self.scope = "::model"

    def load(self, filename):
        self.calls.append(("load", filename))
        self.named = {}
        self.objects = {}
        self.scope = "::model"

    def switchtolayout(self):
        self.calls.append(("layout",))

    def groupscope(self, scope):
        self.calls.append(("scope", scope))
        self.scope = scope

    def cd(self, path):
        self.calls.append(("cd", path))
        assert str(path).isascii()
        self.directory = Path(path)

    def getnamednumber(self, name):
        return 1

    def version(self):
        return "RECORDING_TEST_API"

    def getnamed(self, name, prop):
        if (name, prop) in self.named:
            return self.named[name, prop]
        full = name if name.startswith("::model::") else self.scope + "::" + name
        if full in self.objects and prop in self.objects[full]:
            return self.objects[full][prop]
        if prop.endswith(" bc"):
            return "PML"
        if name == "FDTD":
            return {"z min": -1e-6, "z max": 1.5e-6, "background material": "TEST_SIO2"}[prop]
        if name == "BOX":
            return {"z min": -2e-6, "z max": 0}[prop]
        if name == "cladding":
            return {"z min": 0, "z max": 3e-6, "material": "TEST_SIO2"}[prop]
        if name in ("Slab", "ring", "BusUpper", "BusLower") and prop == "material":
            return "TEST_SI"
        raise AssertionError((name, prop))

    def select(self, name):
        self.calls.append(("select", name))

    def delete(self):
        self.calls.append(("delete",))

    def addstructuregroup(self):
        self.current = {"x": -3.77557e-6, "y": 1.49235e-6, "z": -1.30623e-7}

    def addpoly(self):
        self.current = {"x": 2e-6, "y": -1e-6, "z": 1e-6}

    def addrect(self):
        self.current = {"x": 2e-6, "y": -1e-6, "z": 1e-6}

    def set(self, prop, value):
        self.current[prop] = value
        if prop == "name":
            self.objects[self.scope + "::" + value] = self.current

    def setnamed(self, name, prop, value):
        self.named[name, prop] = value

    def setglobalsource(self, prop, value):
        self.named["global_source", prop] = value

    def setglobalmonitor(self, prop, value):
        self.named["global_monitor", prop] = value

    def save(self, path):
        Path(path).write_bytes(b"recording-test-only")

    def run(self):
        assert (self.directory / "simulation").is_dir()
        self.runs += 1
        if self.fail_run:
            raise RuntimeError("test solver failure")

    def getresult(self, name, result):
        assert result == "T"
        return {
            "lambda": np.linspace(1530e-9, 1565e-9, 11)[::-1, None],
            "T": np.full((11, 1), -0.25 if name == "drop" and self.negative_drop else 0.5),
        }

    def close(self):
        self.closed = True


@pytest.fixture
def station(tmp_path):
    data = default_config().input_dict()
    data["process"].update(
        core_material="TEST_SI",
        upper_cladding="TEST_SIO2",
        box_thickness_nm=2000,
        sidewall_angle_deg=90,
    )
    config = ProjectConfig.model_validate(data)
    api = tmp_path / "api"
    api.mkdir()
    (api / "lumapi.py").write_text("# test only", encoding="utf-8")
    template = tmp_path / "template.fsp"
    template.write_bytes(b"immutable test template")
    settings = StationSettings(
        python_executable=sys.executable,
        lumapi_directory=str(api),
        template_fsp=str(template),
        template_confirmed=True,
        process_reference=config.input_dict()["process"],
        preview_project=config.input_dict(),
    )
    store = JobStore(tmp_path / "workspace")
    store.save_settings(settings)
    return store, settings, config


def test_inputs_are_frozen_and_state_transitions_are_guarded(station):
    store, _, config = station
    identifier = store.enqueue(config, "initial")
    config.geometry.radius_um = 12
    row = store.get(identifier)
    assert json.loads(row["config_json"])["geometry"]["radius_um"] == 8
    assert store.claim(identifier)["status"] == "preparing"
    assert store.claim(identifier) is None
    with pytest.raises(ValueError):
        store.transition(identifier, "preparing", "succeeded")
    store.recover()
    assert store.get(identifier)["status"] == "interrupted"
    retry = store.retry(identifier)
    assert retry != identifier and store.get(retry)["retry_of"] == identifier


def test_second_workstation_owner_is_rejected(station):
    store, _, _ = station
    with workstation_lease(store.state):
        with pytest.raises(ValueError, match="已有"):
            with workstation_lease(store.state):
                pytest.fail("two owners acquired the same workspace")


def test_runner_pins_template_and_repositions_different_geometries(station):
    store, settings, config = station
    api = RecordingFDTD()
    original = Path(settings.template_fsp).read_bytes()
    runner = TemplateRunner(settings, store, lambda **kwargs: api)
    assert api.runs == 0  # connect preflights without consuming a simulation run
    data = config.input_dict()
    data["geometry"].update(
        shape="racetrack",
        radius_um=6.567605512172942,
        straight_length_um=4.5,
        width_mode="segment_sine",
        delta_width_nm=300,
        shape_factor=2,
    )
    project = ProjectConfig.model_validate(data)
    folder = store.workspace / "preview"
    folder.mkdir()
    bundle = runner.prepare(project, folder)
    assert api.named["source", "y"] == pytest.approx(bundle["geometry"]["ports"]["input"][1])
    assert api.named["drop", "y"] == pytest.approx(bundle["geometry"]["ports"]["drop"][1])
    assert api.named["source", "x"] < np.min(np.array(bundle["geometry"]["outer_boundary"])[:, 0])
    assert api.named["through", "x"] > 0
    assert api.named["global_source", "wavelength start"] == pytest.approx(1530e-9)
    assert api.named["global_monitor", "frequency points"] == 1001
    assert all(
        api.named["FDTD", f"{axis} {side} bc"] == "PML"
        for axis in ("x", "y", "z")
        for side in ("min", "max")
    )
    assert api.named["cladding", "x min"] < api.named["FDTD", "x min"]
    assert Path(settings.template_fsp).read_bytes() == original
    assert all(call[1] != settings.template_fsp for call in api.calls if call[0] == "load")
    runner.close()
    assert api.closed


def test_queue_serial_execution_exports_signed_raw_and_standard_csv(station):
    store, settings, config = station
    identifiers = [store.enqueue(config, name) for name in ("first", "second")]
    api = RecordingFDTD()
    runner = TemplateRunner(settings, store, lambda **kwargs: api)
    events = []
    run_batch(store, runner, identifiers, lambda event, **data: events.append((event, data)))
    assert api.runs == 2
    assert [store.get(x)["status"] for x in identifiers] == ["succeeded", "succeeded"]
    statuses = [data["status"] for event, data in events if event == "job"]
    assert statuses == ["preparing", "running", "exporting", "succeeded"] * 2
    folder = Path(store.get(identifiers[0])["output_dir"])
    raw = np.load(folder / "raw_power.npz")
    assert np.all(raw["drop_T"] < 0)
    csv = np.loadtxt(folder / "spectrum.csv", delimiter=",", skiprows=1)
    assert np.all(np.diff(csv[:, 0]) > 0) and np.all(csv[:, 2] == 0.25)
    receipt = json.loads((folder / "receipt.json").read_text("utf-8"))
    assert receipt["config_hash"] == config_hash(config)
    assert receipt["convergence_validated"] is False
    assert receipt["solver_version"] == "RECORDING_TEST_API"


def test_stop_after_current_keeps_remaining_pending(station):
    store, settings, config = station
    identifiers = [store.enqueue(config, str(i)) for i in range(3)]
    api = RecordingFDTD()
    runner = TemplateRunner(settings, store, lambda **kwargs: api)

    def emit(event, **data):
        if data.get("status") == "running":
            store.stop_path.touch()

    run_batch(store, runner, identifiers, emit)
    assert api.runs == 1
    assert [store.get(x)["status"] for x in identifiers] == ["succeeded", "pending", "pending"]


@pytest.mark.parametrize("failure", ["solver", "wrong_sign", "changed_template", "changed_process"])
def test_failure_preserves_history_and_stops_following_jobs(station, failure):
    store, settings, config = station
    api = RecordingFDTD()
    runner = TemplateRunner(settings, store, lambda **kwargs: api)
    if failure == "solver":
        api.fail_run = True
    elif failure == "wrong_sign":
        api.negative_drop = False
    elif failure == "changed_template":
        runner.template.write_bytes(b"tampered")
    else:
        data = config.input_dict()
        data["process"]["waveguide_type"] = "strip"
        data["process"]["etch_depth_nm"] = 220
        config = ProjectConfig.model_validate(data)
    first, second = [store.enqueue(config, name) for name in ("bad", "later")]
    run_batch(store, runner, [first, second], lambda *args, **kwargs: None)
    assert store.get(first)["status"] == "failed"
    assert store.get(second)["status"] == "pending"
    assert not (Path(store.get(first)["output_dir"]) / "receipt.json").exists()
    if failure == "wrong_sign":
        assert (Path(store.get(first)["output_dir"]) / "raw_power.npz").is_file()
        assert not (Path(store.get(first)["output_dir"]) / "spectrum.csv").exists()


def test_template_process_values_override_job_config(station):
    store, settings, config = station
    data = config.input_dict()
    data["process"].update(
        core_material="WRONG_CORE",
        upper_cladding="WRONG_CLAD",
        box_thickness_nm=1234,
        sidewall_angle_deg=80,
    )
    wrong = ProjectConfig.model_validate(data)
    api = RecordingFDTD()
    runner = TemplateRunner(settings, store, lambda **kwargs: api)
    try:
        identifier = store.enqueue(wrong, "template-owned")
        run_batch(store, runner, [identifier], lambda *args, **kwargs: None)
        assert store.get(identifier)["status"] == "succeeded"
        saved = json.loads(
            (Path(store.get(identifier)["output_dir"]) / "config.json").read_text(encoding="utf-8")
        )
        assert saved["process"]["core_material"] == "TEST_SI"
        assert saved["process"]["upper_cladding"] == "TEST_SIO2"
        assert saved["process"]["box_thickness_nm"] == 2000.0
        assert saved["process"]["sidewall_angle_deg"] == 90.0
    finally:
        runner.close()


def test_worker_protocol_connect_run_and_close_uses_one_session(station):
    store, _, config = station
    identifier = store.enqueue(config, "protocol")
    api, events = RecordingFDTD(), []
    commands = io.StringIO(
        "\n".join(
            json.dumps(x)
            for x in [
                {"command": "connect"},
                {"command": "run", "job_ids": [identifier]},
                {"command": "shutdown"},
            ]
        )
    )
    serve(
        store.workspace, commands, lambda event, **data: events.append(event), lambda **kwargs: api
    )
    assert events[0:2] == ["ready", "connected"]
    assert "batch_finished" in events and api.runs == 1 and api.closed


def test_missing_bindings_fail_before_connected(station):
    store, settings, _ = station
    api = RecordingFDTD()
    api.getnamednumber = lambda name: 0 if name == "drop" else 1
    with pytest.raises(ValueError, match="drop"):
        TemplateRunner(settings, store, lambda **kwargs: api)
    assert api.closed and api.runs == 0


def test_background_material_needs_no_artificial_cladding_object(station):
    store, settings, _ = station
    settings.cladding_name = ""
    api = RecordingFDTD()
    runner = TemplateRunner(settings, store, lambda **kwargs: api)
    assert runner.template_process["upper_cladding"] == "TEST_SIO2"
    assert not any(name == "" for name, _ in api.named)
    assert not any(name == "cladding" for name, _ in api.named)
    runner.close()


def test_unicode_archive_uses_ascii_staging_and_keeps_failed_solver_log(tmp_path):
    archive = tmp_path / "器件数据"
    archive.mkdir()
    with pytest.raises(RuntimeError, match="solver failed"):
        with solver_run_directory(archive) as work:
            assert str(work).isascii()
            assert (work / "simulation").is_dir()
            (work / "simulation_p0.log").write_text("ERROR: solver failed", encoding="utf-8")
            raise RuntimeError("solver failed")
    assert (archive / "simulation_p0.log").read_text("utf-8") == "ERROR: solver failed"
    assert not work.exists()


def test_staging_restores_cad_directory_before_cleanup(tmp_path):
    archive = tmp_path / "下一组"
    archive.mkdir()
    api = RecordingFDTD()
    with solver_run_directory(archive, api) as work:
        api.cd(str(work))
    assert api.directory.is_dir()
    assert api.directory != work and not work.exists()


def test_generated_geometry_ignores_inherited_gui_insertion_position(station):
    store, settings, config = station
    api = RecordingFDTD()
    runner = TemplateRunner(settings, store, lambda **kwargs: api)
    folder = store.workspace / "origin-check"
    folder.mkdir()
    runner.prepare(config, folder)
    assert [api.getnamed("ringforge_geometry", axis) for axis in ("x", "y", "z")] == [0, 0, 0]
    for index in range(4):
        name = f"::model::ringforge_geometry::rf_polygon_{index:02d}"
        assert api.getnamed(name, "x") == api.getnamed(name, "y") == 0
        assert api.getnamed(name, "z min") == pytest.approx(90e-9)
    audit = json.loads((folder / "geometry_audit.json").read_text("utf-8"))
    assert audit["group_origin"] == [0, 0, 0] and audit["coordinate_readback_passed"]
    runner.close()


def test_nonzero_group_readback_blocks_preflight(station):
    store, settings, _ = station
    api = RecordingFDTD()
    original_set = api.set

    def ignore_group_z(prop, value):
        if prop == "z" and api.current.get("name") == "ringforge_geometry":
            return
        original_set(prop, value)

    api.set = ignore_group_z
    with pytest.raises(ValueError, match="非零偏移"):
        TemplateRunner(settings, store, lambda **kwargs: api)
    assert api.closed and api.runs == 0


def test_missing_monitor_data_reports_solver_error_and_retains_log(station):
    store, settings, config = station
    api = RecordingFDTD()
    runner = TemplateRunner(settings, store, lambda **kwargs: api)
    api.haveresult = lambda name, result: False
    folder = store.workspace / "no_data"
    folder.mkdir()
    (folder / "simulation_p0.log").write_text("ERROR: current_path missing", encoding="utf-8")
    with pytest.raises(ValueError, match="current_path missing"):
        runner.extract(folder)
    runner.close()


def test_orthogonal_metadata_survives_template_resolution_and_result_export(station):
    from ringforge.experiments import OrthogonalSpec, generate_orthogonal_batch

    store, settings, config = station
    case = generate_orthogonal_batch(
        {"CURRENT": config}, OrthogonalSpec(nominal_first=False)
    ).cases[0]
    identifier = store.enqueue(case.config, case.label)
    runner = TemplateRunner(settings, store, lambda **kwargs: RecordingFDTD())
    try:
        run_batch(store, runner, [identifier], lambda *args, **kwargs: None)
        row = store.get(identifier)
        assert row["status"] == "succeeded", row["error"]
        folder = Path(row["output_dir"])
        receipt = json.loads((folder / "receipt.json").read_text("utf-8"))
        saved = ProjectConfig.model_validate_json((folder / "config.json").read_text("utf-8"))
        assert receipt["experiment"]["row"] == 1
        assert saved.experiment == case.config.experiment
        assert saved.process.etch_depth_nm == case.config.process.etch_depth_nm
    finally:
        runner.close()
