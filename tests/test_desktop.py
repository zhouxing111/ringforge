import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QTextBrowser

from ringforge.analysis import AnalysisOptions
from ringforge.desktop.application import MainWindow, configure_application
from ringforge.desktop.dialogs import BenchmarkDialog, ImportDialog
from ringforge.desktop.orthogonal_dialog import OrthogonalDialog
from ringforge.desktop.session import DesktopSession
from ringforge.plotting import PlotOptions


@pytest.fixture(scope="session")
def qt_app():
    app = QApplication.instance() or QApplication([])
    configure_application(app)
    app.setQuitOnLastWindowClosed(False)
    return app


def wait_for(app, condition, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if condition():
            return
        # Let Python plotting workers acquire the GIL between Qt event pumps.
        time.sleep(0.01)
    raise AssertionError("native UI did not reach the expected state")


@pytest.fixture
def native_window(qt_app, tmp_path):
    window = MainWindow(tmp_path)
    window.show()
    wait_for(qt_app, lambda: window.geometry_valid)
    yield window
    window.session.dirty = False
    window.close()
    qt_app.processEvents()


def test_width_lhs_preview_invalidation_and_queue_archive(qt_app, tmp_path):
    from ringforge.config import default_config
    from ringforge.desktop.width_lhs_dialog import WidthLhsDialog
    from ringforge.jobs import JobStore

    store = JobStore(tmp_path)
    dialog = WidthLhsDialog(default_config(), store)
    dialog.show()
    dialog.fields["count"].setValue(3)
    assert not dialog.enqueue_button.isEnabled()
    assert "3 个名义型号" in dialog.status.text()
    dialog.generate_preview()
    wait_for(qt_app, lambda: dialog.enqueue_button.isEnabled())
    assert dialog.table.rowCount() == 3
    assert dialog.canvas.svg_bytes.startswith(b"<?xml")
    assert dialog.width_canvas.svg_bytes.startswith(b"<?xml")
    assert store.rows() == []
    old = dialog.generated[0][0][0].input_dict()
    dialog.table.selectRow(2)
    wait_for(qt_app, lambda: dialog.enqueue_button.isEnabled())
    assert 2 in dialog.plot_cache
    dialog.fields["maximum_width_max_nm"].setValue(900)
    assert dialog.generated is None
    assert not dialog.enqueue_button.isEnabled()
    assert dialog.table.rowCount() == 0
    assert not dialog.canvas.svg_bytes
    dialog.generate_preview()
    wait_for(qt_app, lambda: dialog.enqueue_button.isEnabled())
    assert dialog.generated[0][0][0].input_dict() != old
    frozen = [c.input_dict() for c, _ in dialog.generated[0]]
    dialog.enqueue()
    wait_for(qt_app, lambda: dialog.result() == QDialog.DialogCode.Accepted)
    assert len(dialog.created_job_ids) == 3
    for index, identifier in enumerate(dialog.created_job_ids):
        assert store.get(identifier)["status"] == "pending"
        folder = store.result_folder(identifier)
        assert json.loads((folder / "requested_config.json").read_text("utf-8")) == frozen[index]
        assert (folder.parent / "width_profile.csv").exists()
    qt_app.processEvents()


def test_manual_fixed_coupling_mode_can_be_edited_and_restored(native_window, qt_app):
    window = native_window
    page = window.geometry_page
    page.width_mode.setCurrentIndex(page.width_mode.findData("coupling_smooth"))
    wait_for(qt_app, lambda: window.geometry_valid)
    assert window.session.validated().geometry.coupling_length_um == 1
    assert page.editors[("geometry", "coupling_length_um")].isEnabled()
    window.change_shape("racetrack")
    wait_for(qt_app, lambda: window.geometry_valid)
    assert window.session.validated().geometry.width_mode == "segment_sine"


def test_native_initial_window_and_zoom(native_window):
    window = native_window
    assert window.geometry_page.canvas.svg_bytes.startswith(b"<?xml")
    assert "50.265" in window.geometry_page.metrics.text()
    assert window.process_page.canvas.svg_bytes
    assert not window.session.dirty
    assert window.process_page.editors[("optical", "band")].text() == "C-band"
    assert window.process_page.editors[("optical", "wavelength_center_nm")].text() == "1550.0"
    canvas = window.geometry_page.canvas
    before = canvas.transform().m11()
    canvas.zoom(1.2)
    assert canvas.transform().m11() == pytest.approx(before * 1.2)
    assert not canvas.fitted
    canvas.fit()
    assert canvas.fitted


def test_template_process_values_are_read_only(native_window):
    window = native_window
    values = {
        "box_thickness_nm": 2000.0,
        "sidewall_angle_deg": 90.0,
        "upper_cladding": "SiO2 (Glass) - Palik",
        "core_material": "Si (Silicon) - Palik",
    }
    assert not window.session.dirty
    window.queue_page.template_process.emit(values)
    for key, expected in values.items():
        edit = window.process_page.editors[("process", key)]
        assert edit.isReadOnly()
        assert edit.text() == str(expected)
    assert window.session.config["process"]["box_thickness_nm"] == 2000.0
    assert not window.session.dirty


def test_native_edit_keystrokes_and_derived_slab(native_window, qt_app):
    window = native_window
    window.navigation.setCurrentRow(1)
    edit = window.process_page.editors[("process", "silicon_thickness_nm")]
    edit.selectAll()
    QTest.keyClicks(edit, "230")
    assert "100 nm" in window.process_page.slab.text()
    wait_for(qt_app, lambda: window.geometry_valid)
    assert window.session.dirty
    assert window.save(False)
    assert DesktopSession(window.session.store.root).validated().process.silicon_thickness_nm == 230


def test_shape_and_invalid_geometry_then_recovery(native_window, qt_app):
    window = native_window
    page = window.geometry_page
    page.shape.setCurrentIndex(page.shape.findData("ellipse"))
    wait_for(qt_app, lambda: window.geometry_valid)
    assert page.editors[("geometry", "axis_ratio")].isEnabled()
    page.shape.setCurrentIndex(page.shape.findData("width_modulated"))
    wait_for(qt_app, lambda: window.geometry_valid)
    assert window.session.validated().geometry.delta_width_nm == 200
    page.editors[("geometry", "radius_um")].setText("1")
    page.editors[("geometry", "width_nm")].setText("5000")
    wait_for(qt_app, lambda: "检查未通过" in page.checks.text())
    assert not window.geometry_valid
    assert not page.canvas.svg_bytes
    assert not window.save(False)
    page.editors[("geometry", "radius_um")].setText("9")
    page.editors[("geometry", "width_nm")].setText("450")
    page.shape.setCurrentIndex(page.shape.findData("circle"))
    wait_for(qt_app, lambda: window.geometry_valid)
    assert "56.548" in page.metrics.text()
    assert not window.banner.isVisible()


def test_debounce_rejects_stale_background_results(native_window, qt_app):
    window = native_window
    edit = window.geometry_page.editors[("geometry", "radius_um")]
    old_generation = window.generations["geometry"]
    edit.setText("9")
    edit.setText("10")
    window.task_done("geometry", old_generation, object())
    wait_for(qt_app, lambda: window.geometry_valid)
    assert "62.831" in window.geometry_page.metrics.text()


def test_snapshot_and_native_session_exports(native_window, qt_app, tmp_path):
    window = native_window
    window.geometry_page.editors[("variation", "cd_bias_nm")].setText("10")
    wait_for(qt_app, lambda: window.geometry_valid)
    assert "170.00 nm" in window.geometry_page.metrics.text()
    assert window.save(True)
    saved = window.session.store.designs()
    assert len(saved) == 1
    for fmt, prefix in (("json", b"{"), ("svg", b"<?xml"), ("png", b"\x89PNG"), ("pdf", b"%PDF")):
        path = tmp_path / ("geometry." + fmt)
        window.session.export_geometry(path)
        assert path.read_bytes().startswith(prefix)
    bundle = json.loads((tmp_path / "geometry.json").read_text(encoding="utf-8"))
    assert bundle["effective_config"]["geometry"]["gap_nm"] == 170
    assert bundle["geometry"]["coordinate_unit"] == "m"
    window.session.export_config(tmp_path / "project.yaml")
    window.session.load_snapshot(saved[0]["id"])
    assert window.session.dirty
    assert window.session.validated().variation.cd_bias_nm == 10


def test_native_csv_dialog_explicit_mapping_and_analysis(native_window, qt_app, tmp_path):
    window = native_window
    raw = tmp_path / "negative_drop.csv"
    text = "lambda,T,D\r\n" + "".join(
        f"{(1500 + i) * 1e-9},0.8,{-0.5 if i == 10 else -0.01}\r\n" for i in range(21)
    )
    raw.write_bytes(text.encode())
    dialog = ImportDialog(window.session.catalog, window)
    dialog.load_file(raw)
    dialog.unit.setCurrentIndex(dialog.unit.findData("m"))
    dialog.through.setCurrentIndex(dialog.through.findData("T"))
    dialog.drop.setCurrentIndex(dialog.drop.findData("D"))
    dialog.sign.setCurrentIndex(dialog.sign.findData(-1))
    dialog.import_file()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert raw.read_bytes() == text.encode()
    dataset_id = dialog.dataset_id
    window.analysis_page.populate(window.session.catalog, [dataset_id])
    window.navigation.setCurrentRow(2)
    window.schedule_analysis()
    wait_for(qt_app, lambda: window.analysis_valid)
    assert window.analysis_page.table.rowCount() == 1
    assert window.analysis_page.canvas.svg_bytes
    for fmt in ("json", "csv", "svg", "png", "pdf"):
        target = tmp_path / ("analysis." + fmt)
        window.session.export_analysis(target, [dataset_id], AnalysisOptions(), PlotOptions())
        assert target.stat().st_size > 100
    window.analysis_page.scale.setCurrentIndex(1)
    wait_for(qt_app, lambda: window.analysis_valid)
    window.analysis_page.minimum.setText("1600")
    window.schedule_analysis()
    wait_for(qt_app, lambda: "不足两个样本" in window.analysis_page.statistics.text())
    assert not window.analysis_page.canvas.svg_bytes
    window.analysis_page.reset_window()
    wait_for(qt_app, lambda: window.analysis_valid)
    window.session.catalog.refresh()
    assert dataset_id in window.session.catalog.datasets


def test_native_csv_dialog_rejects_bad_data(native_window, tmp_path):
    path = tmp_path / "invalid.csv"
    path.write_text("wavelength_nm,through\n" + "\n".join(f"{1500 + i},nan" for i in range(6)))
    dialog = ImportDialog(native_window.session.catalog, native_window)
    dialog.load_file(path)
    dialog.import_file()
    assert dialog.dataset_id is None
    assert "NaN" in dialog.error.text()


def test_native_close_can_cancel_unsaved_edits(native_window, monkeypatch):
    window = native_window
    window.geometry_page.editors[("geometry", "radius_um")].setText("9")
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **kw: QMessageBox.StandardButton.Cancel)
    assert not window.close()
    assert window.isVisible()
    assert not window.closing


def test_cli_default_launches_desktop_without_server(monkeypatch, tmp_path):
    import ringforge.cli
    import ringforge.desktop.application

    requested = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["ringforge"])
    monkeypatch.setattr(
        ringforge.desktop.application, "launch", lambda path: requested.append(path) or 0
    )
    with pytest.raises(SystemExit) as exit:
        ringforge.cli.main()
    assert exit.value.code == 0
    assert requested == [Path.cwd()]


def test_desktop_import_has_no_web_dependency():
    code = (
        "import sys; import ringforge.desktop.application; "
        "assert 'fastapi' not in sys.modules; "
        "assert 'uvicorn' not in sys.modules; "
        "assert 'PySide6.QtWebEngineWidgets' not in sys.modules"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_native_local_documentation_available(native_window):
    browsers = native_window.docs_page.findChildren(QTextBrowser)
    assert len(browsers) == 8
    assert any("Windows" in browser.toPlainText() for browser in browsers)
    assert all(not browser.openExternalLinks() for browser in browsers)


def test_native_benchmark_library_loads_all_six_cases(native_window, qt_app, tmp_path):
    window = native_window
    dialog = BenchmarkDialog(window)
    assert dialog.table.rowCount() == 6
    for index in range(6):
        dialog.table.selectRow(index)
        assert dialog.design_id == f"D{index + 1:02d}"
        assert dialog.canvas.svg_bytes
        assert dialog.width_canvas.svg_bytes
    window.load_benchmark("D06")
    wait_for(qt_app, lambda: window.geometry_valid)
    assert window.session.validated().geometry.shape == "racetrack"
    assert window.session.validated().geometry.delta_width_nm == 300
    assert window.session.validated().optical.wavelength_center_nm == 1550
    assert window.session.validated().source_reference == "CBAND_PILOT_3X2/D06"
    assert window.geometry_page.width_canvas.svg_bytes
    window.geometry_page.plot_tabs.setCurrentIndex(1)
    assert window.geometry_page.active_canvas() is window.geometry_page.width_canvas
    output = tmp_path / "width.svg"
    window.session.export_geometry(output, view="width")
    assert b"Ring width (nm)" in output.read_bytes()
    assert window.save(True)


def test_width_mode_can_be_changed_independently_of_shape(native_window, qt_app):
    window = native_window
    window.geometry_page.shape.setCurrentIndex(window.geometry_page.shape.findData("racetrack"))
    window.geometry_page.width_mode.setCurrentIndex(
        window.geometry_page.width_mode.findData("segment_sine")
    )
    wait_for(qt_app, lambda: window.geometry_valid)
    assert window.session.validated().geometry.delta_width_nm == 300
    window.geometry_page.width_mode.setCurrentIndex(
        window.geometry_page.width_mode.findData("uniform")
    )
    wait_for(qt_app, lambda: window.geometry_valid)
    assert window.session.validated().geometry.delta_width_nm == 0


def test_native_queue_freezes_inputs_and_applies_current_process_to_six_cases(native_window):
    window = native_window
    queue = window.queue_page
    assert not queue.start_button.isEnabled()
    queue.add_current()
    window.session.change("process", "silicon_thickness_nm", 230)
    queue.add_pilot()
    rows = queue.store.rows()
    assert len(rows) == 7
    assert json.loads(rows[0]["config_json"])["process"]["silicon_thickness_nm"] == 220
    assert all(
        json.loads(row["config_json"])["process"]["silicon_thickness_nm"] == 230 for row in rows[1:]
    )
    assert {json.loads(row["config_json"])["geometry"]["shape"] for row in rows[1:]} == {
        "circle",
        "ellipse",
        "racetrack",
    }
    assert all(row["status"] == "pending" for row in rows)


def test_native_queue_captures_start_scope_and_keeps_later_inputs_pending(
    native_window, monkeypatch
):
    queue = native_window.queue_page
    queue.add_pilot()
    commands = []
    monkeypatch.setattr(queue, "send", lambda command, **data: commands.append((command, data)))
    queue.handle_event(
        {"event": "connected", "version": "TEST_PROTOCOL", "template_sha256": "test"}
    )
    queue.start_batch()
    assert commands[0][0] == "run" and len(commands[0][1]["job_ids"]) == 6
    assert queue.busy
    queue.add_current()
    assert len(queue.store.rows()) == 7
    queue.stop_batch()
    assert queue.store.stop_path.exists()
    queue.handle_event({"event": "batch_finished"})
    assert not queue.busy
    assert len(commands[0][1]["job_ids"]) == 6
    log = (queue.store.state / "client.log").read_text("utf-8")
    assert "TEST_PROTOCOL" in log and "batch_finished" in log


def test_native_window_protects_active_solver_queue(native_window):
    window = native_window
    window.queue_page.busy = True
    assert not window.close()
    assert window.isVisible()
    window.queue_page.busy = False


def test_native_l25_preview_edit_invalidation_and_export(native_window, tmp_path):
    dialog = OrthogonalDialog(native_window.session.validated(), native_window.queue_page.store)
    dialog.generate_preview()
    assert dialog.preview.rowCount() == 25
    assert "L25-13" in dialog.preview.item(0, 0).text()
    assert dialog.batch.cases[0].config.geometry.radius_um == 8
    assert dialog.enqueue_button.isEnabled()
    dialog.factors.item(0, 1).setText("10")
    assert dialog.batch is None and not dialog.enqueue_button.isEnabled()
    dialog.generate_preview()
    assert dialog.batch.cases[0].config.geometry.radius_um == 10
    report = dialog.export_to(tmp_path / "l25")
    assert report["case_count"] == 25
    assert (tmp_path / "l25/conditions.csv").exists()
    dialog.factors.item(1, 2).setText("0")
    dialog.generate_preview()
    assert dialog.batch is None and dialog.preview.rowCount() == 0
    assert dialog.message.text()
    assert not native_window.queue_page.store.rows()


def test_native_l25_150_case_batch_is_enqueued_with_trace(native_window):
    dialog = OrthogonalDialog(native_window.session.validated(), native_window.queue_page.store)
    dialog.scope.setCurrentIndex(dialog.scope.findData("pilot"))
    dialog.generate_preview()
    assert dialog.preview.rowCount() == 150
    dialog.enqueue()
    assert dialog.result() == QDialog.DialogCode.Accepted
    rows = native_window.queue_page.store.rows()
    assert len(rows) == 150 and len(dialog.created_job_ids) == 150
    assert all(row["status"] == "pending" for row in rows)
    assert [
        json.loads(row["config_json"])["experiment"]["execution_order"] for row in rows
    ] == list(range(1, 151))
    assert all(json.loads(row["config_json"])["experiment"]["row"] == 13 for row in rows[:6])


def test_editing_an_orthogonal_case_detaches_its_trace(native_window):
    from ringforge.experiments import generate_orthogonal_batch

    config = (
        generate_orthogonal_batch({"CURRENT": native_window.session.validated()}).cases[0].config
    )
    native_window.session.config = config.input_dict()
    native_window.session.change("geometry", "gap_nm", 190)
    assert native_window.session.validated().experiment is None


def test_multiselect_delete_and_clear_queue_preserve_data(native_window, qt_app):
    from PySide6.QtCore import QItemSelectionModel, Qt

    queue = native_window.queue_page
    native_window.navigation.setCurrentRow(4)
    queue.add_pilot()
    selected = queue.store.rows()[:2]
    selection = queue.table.selectionModel()
    for index in (0, 1):
        selection.select(
            queue.table.model().index(index, 0),
            QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
        )
    queue.table.setFocus()
    qt_app.processEvents()
    QTest.keyClick(queue.table, Qt.Key.Key_Delete)
    qt_app.processEvents()
    assert len(queue.store.rows()) == 4
    assert all(queue.store.result_folder(row["id"]).exists() for row in selected)
    active = queue.store.rows()[0]["id"]
    queue.store.claim(active)
    queue.clear_queue()
    assert [row["id"] for row in queue.store.rows()] == [active]


def test_model_sweep_live_count_preview_and_hierarchical_archive(native_window):
    from ringforge.desktop.sweep_dialog import SweepDialog

    dialog = SweepDialog(native_window.session.validated(), native_window.queue_page.store)
    dialog.mode.setCurrentIndex(dialog.mode.findData("l25"))
    dialog.refresh_count()
    assert "25" in dialog.count_label.text()
    dialog.generate_preview()
    assert dialog.preview.rowCount() == 25
    dialog.errors.item(0, 3).setText("1")
    assert not dialog.enqueue_button.isEnabled()
    dialog.errors.item(0, 3).setText("2.5")
    dialog.generate_preview()
    dialog.enqueue()
    assert len(dialog.created_job_ids) == 25
    folders = [dialog.store.result_folder(x) for x in dialog.created_job_ids]
    assert len({p.parent for p in folders}) == 1
    assert sum(p.name == "nominal" for p in folders) == 1
