"""Native workstation controls; the solver lives in a separate Python process."""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from ringforge.benchmarks import pilot_config, pilot_manifest
from ringforge.desktop.widgets import button, card, label, scroll
from ringforge.jobs import JobStore, StationSettings
from ringforge.models import ProjectConfig

STATUS = {
    "pending": "待运行",
    "preparing": "准备工程",
    "running": "仿真中",
    "exporting": "导出结果",
    "succeeded": "完成（未验证收敛）",
    "failed": "失败",
    "interrupted": "中断",
    "cancelled": "已取消",
}


class QueuePage(QWidget):
    datasets_changed = Signal()
    connection_changed = Signal(bool)
    template_process = Signal(dict)
    jobs_added = Signal(int)

    def __init__(self, workspace, config_getter):
        super().__init__()
        self.store, self.config_getter = JobStore(workspace), config_getter
        self.connected, self.busy = False, False
        self.buffer = b""
        self.process = QProcess(self)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.readyReadStandardError.connect(self.read_error)
        self.process.finished.connect(self.process_finished)
        self.process.errorOccurred.connect(self.process_error)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        settings, form_body = card("工作站与基准模板")
        settings.setMaximumWidth(350)
        fields = QWidget()
        form = QFormLayout(fields)
        form.setContentsMargins(0, 0, 0, 0)
        self.fields = {}
        current = self.store.settings()
        for key, title, chooser in (
            ("python_executable", "Python 解释器", "python"),
            ("lumapi_directory", "Ansys API 目录", "directory"),
            ("template_fsp", "基准 .fsp", "fsp"),
            ("geometry_group", "可替换几何组", None),
            ("solver_name", "FDTD 区域", None),
            ("source_name", "模式光源", None),
            ("through_monitor", "Through 监视器", None),
            ("drop_monitor", "Drop 监视器", None),
            ("box_name", "BOX 对象", None),
            ("cladding_name", "上包层对象（用背景时留空）", None),
            ("mesh_name", "局部网格（可选）", None),
            ("port_offset_um", "端口距环外缘 / µm", None),
            ("pml_buffer_um", "端口至区域边缘 / µm", None),
            ("transverse_margin_um", "横向余量 / µm", None),
        ):
            edit = QLineEdit(str(getattr(current, key)))
            edit.setObjectName("station_" + key)
            self.fields[key] = edit
            if chooser:
                row = QWidget()
                layout = QHBoxLayout(row)
                layout.setContentsMargins(0, 0, 0, 0)
                layout.addWidget(edit, 1)
                layout.addWidget(button("…", lambda k=key, c=chooser: self.choose(k, c)))
                form.addRow(title, row)
            else:
                form.addRow(title, edit)
        self.signs = {}
        for key, title in (("through_sign", "Through 方向"), ("drop_sign", "Drop 方向")):
            combo = QComboBox()
            combo.addItem("×1 · 正向", 1)
            combo.addItem("×−1 · 负向", -1)
            combo.setCurrentIndex(combo.findData(getattr(current, key)))
            self.signs[key] = combo
            form.addRow(title, combo)
        self.confirmed = QCheckBox("已按接入文档核对模板及当前工艺")
        self.confirmed.setChecked(
            current.template_confirmed
            and current.process_reference == self.config_getter().input_dict()["process"]
        )
        for edit in self.fields.values():
            edit.textChanged.connect(lambda _text: self.confirmed.setChecked(False))
        for combo in self.signs.values():
            combo.currentIndexChanged.connect(lambda _index: self.confirmed.setChecked(False))
        form.addRow(self.confirmed)
        self.settings_panel = fields
        form_body.addWidget(scroll(fields), 1)
        form_body.addWidget(button("保存连接设置", self.save_settings))
        outer.addWidget(settings)
        content, body = card("FDTD 串行任务队列")
        self.state_label = label(
            "未连接 · 在 Windows 工作站启动一个由 RingForge 管理的可见 FDTD 会话", "muted"
        )
        body.addWidget(self.state_label)
        first = QHBoxLayout()
        self.connect_button = button("连接 FDTD", self.connect_solver)
        self.disconnect_button = button("断开连接", self.disconnect_solver)
        self.start_button = button("开始排队运行", self.start_batch, "primary")
        self.stop_button = button("本轮结束后停止", self.stop_batch)
        for item in (
            self.connect_button,
            self.disconnect_button,
            self.start_button,
            self.stop_button,
        ):
            first.addWidget(item)
        body.addLayout(first)
        second = QHBoxLayout()
        second.addWidget(button("当前设计入队", self.add_current))
        second.addWidget(button("六组基准入队", self.add_pilot))
        second.addWidget(button("取消所选待运行项", self.cancel_selected))
        second.addWidget(button("重试所选失败项", self.retry_selected))
        body.addLayout(second)
        queue_actions = QHBoxLayout()
        queue_actions.addWidget(button("移除选中 · Delete", self.remove_selected))
        queue_actions.addWidget(button("清空队列", self.clear_queue))
        queue_actions.addWidget(label("Shift 连选 / Ctrl 多选；保留配置与结果", "muted"))
        body.addLayout(queue_actions)
        body.addWidget(button("型号与误差范围扫描 · 实时组数 / 存储…", self.show_sweep, "tonal"))
        body.addWidget(button("非均匀线宽 LHS · 几何 / 线宽预览…", self.show_width_lhs, "tonal"))
        body.addWidget(button("L25 正交工况 · 生成 / 预览 / 入队…", self.show_orthogonal, "tonal"))
        body.addWidget(
            label(
                "六组基准入队会套用当前工艺、光学和仿真设置。任务参数入队后冻结；后续编辑不改变已排队任务。",
                "muted",
            )
        )
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["任务", "状态", "配置指纹", "错误 / 输出目录"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self.delete_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.table)
        self.delete_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.delete_shortcut.activated.connect(self.remove_selected)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        body.addWidget(self.table, 1)
        log_actions = QHBoxLayout()
        log_actions.addWidget(label("运行日志", "fieldLabel"))
        log_actions.addStretch()
        log_actions.addWidget(button("终止本软件工作进程…", self.abort_worker, "dangerText"))
        body.addLayout(log_actions)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(500)
        self.log.setMaximumHeight(120)
        body.addWidget(self.log)
        outer.addWidget(content, 1)
        self.refresh()
        self.update_buttons()

    @property
    def worker_alive(self):
        return self.process.state() != QProcess.ProcessState.NotRunning

    def choose(self, key, kind):
        if kind == "directory":
            path = QFileDialog.getExistingDirectory(self, "选择含 lumapi.py 的目录")
        else:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "选择文件",
                "",
                "FDTD (*.fsp)" if kind == "fsp" else "Python (python.exe);;所有文件 (*)",
            )
        if path:
            self.fields[key].setText(path)

    def settings_value(self):
        data = {key: edit.text().strip() for key, edit in self.fields.items()}
        data.update({key: combo.currentData() for key, combo in self.signs.items()})
        data["template_confirmed"] = self.confirmed.isChecked()
        data["process_reference"] = self.config_getter().input_dict()["process"]
        data["preview_project"] = self.config_getter().input_dict()
        return StationSettings.model_validate(data)

    def report(self, exc):
        self.log.appendPlainText(str(exc))
        self.persist_log(str(exc))

    def persist_log(self, text):
        try:
            self.store.state.mkdir(parents=True, exist_ok=True)
            with (self.store.state / "client.log").open("a", encoding="utf-8") as stream:
                stream.write(datetime.now(timezone.utc).isoformat() + " " + text + "\n")
        except OSError:
            # Failure to write a diagnostic log must not break the worker protocol.
            pass

    def save_settings(self):
        try:
            if self.worker_alive:
                raise ValueError("连接期间设置已冻结，请先断开连接")
            self.store.save_settings(self.settings_value())
            self.report("已保存工作站设置")
        except (ValueError, OSError) as exc:
            self.report(exc)

    def connect_solver(self):
        try:
            if self.worker_alive:
                return
            if sys.platform != "win32":
                raise ValueError(
                    "请将客户端安装到 FDTD 所在的 Windows 工作站；当前没有 Windows 远程桥接"
                )
            settings = self.settings_value()
            if getattr(sys, "frozen", False) and (
                Path(settings.python_executable).name.lower() == "ringforge.exe"
            ):
                # A saved path may point at an older packaged build; host the
                # worker with the app that is actually running.
                settings.python_executable = sys.executable
            settings.check()
            self.store.save_settings(settings)
            self.busy = True
            self.buffer = b""
            worker_args = [
                "-u",
                "-m",
                "ringforge.solver_worker",
                "--workspace",
                str(self.store.workspace),
            ]
            if (
                getattr(sys, "frozen", False)
                and Path(settings.python_executable).resolve() == Path(sys.executable).resolve()
            ):
                # The packaged app can host the solver worker itself.
                worker_args = ["--ringforge-worker", "--workspace", str(self.store.workspace)]
            self.process.setProgram(settings.python_executable)
            self.process.setArguments(worker_args)
            self.process.setWorkingDirectory(str(self.store.workspace))
            self.process.start()
            self.state_label.setText("正在启动工作进程并连接 FDTD…")
            self.update_buttons()
        except (ValueError, OSError) as exc:
            self.report(exc)

    def send(self, command, **data):
        self.process.write(
            (json.dumps({"command": command, **data}, ensure_ascii=False) + "\n").encode("utf-8")
        )

    def handle_event(self, data):
        self.persist_log(json.dumps(data, ensure_ascii=False))
        event = data["event"]
        if event == "ready":
            self.send("connect")
        elif event == "connected":
            self.connected, self.busy = True, False
            self.connection_changed.emit(True)
            self.template_process.emit(data.get("process") or {})
            self.state_label.setText(
                "已连接 · " + data["version"] + " · 模板 " + data["template_sha256"][:12]
            )
        elif event == "batch_started":
            self.busy = True
            self.state_label.setText("正在串行运行已冻结的任务列表")
        elif event == "batch_finished":
            self.busy = False
            self.state_label.setText("本次队列已结束 · 可继续开始剩余任务或断开连接")
            self.datasets_changed.emit()
        elif event in ("error", "fatal"):
            self.busy = False
            self.report(data["error"])
            if not self.connected:
                self.send("shutdown")
        elif event == "job":
            self.report(
                data["id"][:8]
                + " · "
                + STATUS[data["status"]]
                + (" · " + data["error"] if data.get("error") else "")
            )
        self.refresh()
        self.update_buttons()

    def read_output(self):
        self.buffer += bytes(self.process.readAllStandardOutput())
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            text = line.decode("utf-8", errors="replace")
            if text.startswith("RINGFORGE_EVENT "):
                try:
                    self.handle_event(json.loads(text[len("RINGFORGE_EVENT ") :]))
                except (ValueError, KeyError) as exc:
                    self.report(exc)
            elif text:
                self.report(text)

    def read_error(self):
        self.report(bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace"))

    def process_error(self, error):
        self.report(self.process.errorString())
        if error == QProcess.ProcessError.FailedToStart:
            self.connected, self.busy = False, False
            self.update_buttons()

    def process_finished(self, code, _status):
        self.connected, self.busy = False, False
        self.connection_changed.emit(False)
        self.state_label.setText(
            "未连接" + (" · 工作进程异常退出，重新连接后恢复任务状态" if code else "")
        )
        self.refresh()
        self.update_buttons()

    def update_buttons(self):
        self.connect_button.setEnabled(not self.worker_alive and not self.busy)
        self.disconnect_button.setEnabled(self.connected and not self.busy)
        self.start_button.setEnabled(self.connected and not self.busy)
        self.stop_button.setEnabled(self.connected and self.busy)
        self.settings_panel.setEnabled(not self.worker_alive and not self.busy)

    def disconnect_solver(self):
        if not self.busy and self.worker_alive:
            self.busy = True
            self.send("shutdown")
            self.update_buttons()

    def abort_worker(self):
        if not self.worker_alive:
            return
        choice = QMessageBox.warning(
            self,
            "终止工作进程",
            "将终止 RingForge 启动的工作进程，当前任务的结果可能不完整。下次连接会将其标记为中断；不会终止其他手动打开的 FDTD 进程。是否继续？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if choice == QMessageBox.StandardButton.Yes:
            self.process.kill()

    def start_batch(self):
        if not self.connected or self.busy:
            return
        pending = [row["id"] for row in self.store.rows() if row["status"] == "pending"]
        if not pending:
            self.report("没有待运行任务")
            return
        self.store.stop_path.unlink(missing_ok=True)
        self.busy = True
        self.send("run", job_ids=pending)
        self.update_buttons()

    def stop_batch(self):
        self.store.state.mkdir(parents=True, exist_ok=True)
        self.store.stop_path.touch()
        self.report("已请求在当前任务完成后停止；未开始的任务保留待运行状态")

    def add_current(self):
        try:
            config = self.config_getter()
            self.store.enqueue(config, config.source_reference or "当前 " + config.geometry.shape)
            self.refresh()
        except (ValueError, OSError) as exc:
            self.report(exc)

    def show_orthogonal(self):
        from ringforge.desktop.orthogonal_dialog import OrthogonalDialog

        try:
            dialog = OrthogonalDialog(self.config_getter(), self.store, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.refresh()
                self.report(
                    f"已加入 {len(dialog.created_job_ids)} 个 L25 工况，点击开始后按预览顺序运行。"
                )
                self.jobs_added.emit(len(dialog.created_job_ids))
        except (ValueError, OSError) as exc:
            self.report(exc)

    def show_width_lhs(self):
        from ringforge.desktop.width_lhs_dialog import WidthLhsDialog

        try:
            dialog = WidthLhsDialog(self.config_getter(), self.store, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.refresh()
                self.report(f"已保存非均匀线宽 LHS 批次，加入 {len(dialog.created_job_ids)} 项任务")
                self.jobs_added.emit(len(dialog.created_job_ids))
        except (ValueError, OSError) as exc:
            self.report(exc)

    def show_sweep(self):
        from ringforge.desktop.sweep_dialog import SweepDialog

        try:
            dialog = SweepDialog(self.config_getter(), self.store, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.refresh()
                self.report(f"已保存型号与误差批次，加入 {len(dialog.created_job_ids)} 项任务")
                self.jobs_added.emit(len(dialog.created_job_ids))
        except (ValueError, OSError) as exc:
            self.report(exc)

    def add_pilot(self):
        try:
            current = self.config_getter().input_dict()
            for case in pilot_manifest()["designs"]:
                data = pilot_config(case["id"]).input_dict()
                for section in ("process", "optical", "simulation"):
                    data[section] = current[section]
                self.store.enqueue(
                    ProjectConfig.model_validate(data), case["id"] + " · " + case["label"]
                )
            self.refresh()
        except (ValueError, OSError) as exc:
            self.report(exc)

    def selected_id(self):
        row = self.table.currentRow()
        return self.rows[row]["id"] if 0 <= row < len(self.rows) else None

    def selected_ids(self):
        return [
            self.rows[index.row()]["id"] for index in self.table.selectionModel().selectedRows()
        ]

    def remove_selected(self):
        try:
            count = self.store.remove_from_queue(self.selected_ids())
            self.refresh()
            self.report(f"已从队列移除 {count} 项，配置与结果仍保留在数据目录")
        except (ValueError, OSError) as exc:
            self.report(exc)

    def clear_queue(self):
        try:
            ids = [
                row["id"]
                for row in self.store.rows()
                if row["status"] not in ("preparing", "running", "exporting")
            ]
            count = self.store.remove_from_queue(ids)
            self.refresh()
            self.report(f"已清空 {count} 项，运行中的任务仍保留；配置与结果未删除")
        except (ValueError, OSError) as exc:
            self.report(exc)

    def cancel_selected(self):
        try:
            for identifier in self.selected_ids():
                self.store.transition(identifier, "pending", "cancelled")
            self.refresh()
        except ValueError as exc:
            self.report(exc)

    def retry_selected(self):
        try:
            for identifier in self.selected_ids():
                self.store.retry(identifier)
            self.refresh()
        except ValueError as exc:
            self.report(exc)

    def refresh(self):
        selected = set(self.selected_ids()) if hasattr(self, "rows") else set()
        self.rows = self.store.rows()
        self.table.setRowCount(len(self.rows))
        self.table.clearSelection()
        for index, row in enumerate(self.rows):
            for col, text in enumerate(
                (
                    row["label"],
                    STATUS[row["status"]],
                    row["config_hash"][:12],
                    row["error"] or row["output_dir"] or row.get("planned_output_dir") or "",
                )
            ):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.table.setItem(index, col, item)
            if row["id"] in selected:
                from PySide6.QtCore import QItemSelectionModel

                self.table.selectionModel().select(
                    self.table.model().index(index, 0),
                    QItemSelectionModel.SelectionFlag.Select
                    | QItemSelectionModel.SelectionFlag.Rows,
                )

    def shutdown_for_close(self):
        if self.busy:
            self.report("任务正在运行或连接中，请等待完成；可请求本轮结束后停止")
            return False
        if self.worker_alive:
            self.send("shutdown")
            return self.process.waitForFinished(3000)
        return True
