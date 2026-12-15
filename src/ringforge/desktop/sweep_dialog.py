"""Two-stage model and tolerance sweep editor."""

import json
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ringforge.config import atomic_write
from ringforge.desktop.widgets import button, label
from ringforge.models import ProjectConfig
from ringforge.sweeps import ERROR_PATHS, PARAMETERS, generate_model_families, sweep_size


class SweepDialog(QDialog):
    def __init__(self, config, store, parent=None):
        super().__init__(parent)
        self.setWindowTitle("型号与误差扫描")
        self.resize(1040, 800)
        self.config, self.store = config, store
        self.created_job_ids = []
        self.generated = None
        layout = QVBoxLayout(self)
        layout.addWidget(
            label("先定义名义型号，再为每个型号生成误差工况；所有误差均相对该型号施加。", "muted")
        )
        form = QFormLayout()
        self.batch_name = QLineEdit("microring")
        self.data_root = QLineEdit(str(store.workspace / "data"))
        folder = QWidget()
        row = QHBoxLayout(folder)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.data_root, 1)
        row.addWidget(button("选择数据目录…", self.choose_folder))
        self.mode = QComboBox()
        self.mode.addItem("仅名义型号", "nominal")
        self.mode.addItem("误差范围全组合", "cartesian")
        self.mode.addItem("误差 L25 正交（四因素 × 五水平）", "l25")
        form.addRow("批次名称", self.batch_name)
        form.addRow("数据目录", folder)
        form.addRow("每个型号的误差方案", self.mode)
        layout.addLayout(form)
        tabs = QTabWidget()
        self.nominal = QTableWidget(len(PARAMETERS), 5)
        self.nominal.setHorizontalHeaderLabels(["启用", "型号参数", "起始", "终止", "步长"])
        self.enabled = []
        for i, (path, (name, unit)) in enumerate(PARAMETERS.items()):
            check = QCheckBox()
            self.enabled.append(check)
            self.nominal.setCellWidget(i, 0, check)
            item = QTableWidgetItem(name + (f" / {unit}" if unit else ""))
            from PySide6.QtCore import Qt

            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.nominal.setItem(i, 1, item)
            section, key = path.split(".")
            value = config.input_dict()[section][key]
            for col, text in enumerate((value, value, 1), 2):
                self.nominal.setItem(i, col, QTableWidgetItem(str(text)))
            check.toggled.connect(self.invalidate)
        self.errors = QTableWidget(4, 4)
        self.errors.setHorizontalHeaderLabels(["误差因素 / nm", "最小偏差", "最大偏差", "步长"])
        for i, (key, (path, _)) in enumerate(ERROR_PATHS.items()):
            item = QTableWidgetItem(PARAMETERS[path][0])
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.errors.setItem(i, 0, item)
            for col, value in enumerate((-5, 5, 2.5), 1):
                self.errors.setItem(i, col, QTableWidgetItem(str(value)))
        for table in (self.nominal, self.errors):
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.nominal.itemChanged.connect(self.invalidate)
        self.errors.itemChanged.connect(self.invalidate)
        self.mode.currentIndexChanged.connect(self.invalidate)
        tabs.addTab(self.nominal, "① 名义型号范围（不勾选则使用当前值）")
        tabs.addTab(self.errors, "② 型号内误差范围（半径误差也用 nm）")
        layout.addWidget(tabs, 2)
        self.count_label = label("", "banner")
        layout.addWidget(self.count_label)
        self.preview = QTableWidget(0, 6)
        self.preview.setHorizontalHeaderLabels(
            ["型号 / 工况", "半径 µm", "间隙 nm", "线宽 nm", "刻蚀 nm", "误差 nm"]
        )
        self.preview.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.preview.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.preview, 1)
        actions = QHBoxLayout()
        actions.addWidget(button("载入扫描配置…", self.load_recipe))
        actions.addWidget(button("保存扫描配置…", self.save_recipe))
        actions.addWidget(button("检查并预览", self.generate_preview))
        self.enqueue_button = button("保存批次并入队", self.enqueue, "primary")
        self.enqueue_button.setEnabled(False)
        actions.addWidget(self.enqueue_button)
        actions.addWidget(button("关闭", self.reject))
        layout.addLayout(actions)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(120)
        self.timer.timeout.connect(self.refresh_count)
        self.refresh_count()

    def specification(self):
        axes = []
        for i, path in enumerate(PARAMETERS):
            if self.enabled[i].isChecked():
                axes.append(
                    {
                        "parameter": path,
                        **dict(
                            zip(
                                ("start", "stop", "step"),
                                [self.nominal.item(i, col).text() for col in (2, 3, 4)],
                            )
                        ),
                    }
                )
        errors = {
            key: dict(
                zip(
                    ("start", "stop", "step"),
                    [self.errors.item(i, col).text() for col in (1, 2, 3)],
                )
            )
            for i, key in enumerate(ERROR_PATHS)
        }
        return axes, errors, self.mode.currentData()

    def invalidate(self, *_):
        self.generated = None
        self.enqueue_button.setEnabled(False)
        self.preview.setRowCount(0)
        self.timer.start()

    def refresh_count(self):
        try:
            models, cases, _ = sweep_size(*self.specification())
            self.count_label.setText(
                f"{models} 个名义型号 × 每型号 {cases} 组（含名义参考） = 共 {models * cases} 组。"
            )
        except (ValueError, TypeError, ArithmeticError) as exc:
            self.count_label.setText(str(exc))

    def generate_preview(self):
        self.generated = None
        self.enqueue_button.setEnabled(False)
        self.preview.setRowCount(0)
        try:
            self.generated = generate_model_families(self.config, *self.specification())
            entries, recipe = self.generated
            self.preview.setRowCount(len(entries))
            for row, ((config, name), condition) in enumerate(zip(entries, recipe["conditions"])):
                values = (
                    name,
                    config.geometry.radius_um,
                    config.geometry.gap_nm,
                    config.geometry.width_nm,
                    config.process.etch_depth_nm,
                    json.dumps(condition["offsets_nm"], ensure_ascii=False),
                )
                for col, value in enumerate(values):
                    self.preview.setItem(row, col, QTableWidgetItem(str(value)))
            self.enqueue_button.setEnabled(True)
            self.refresh_count()
        except (ValueError, TypeError, ArithmeticError, NotImplementedError) as exc:
            self.count_label.setText(str(exc))

    def enqueue(self):
        if self.generated is None:
            return
        try:
            entries, recipe = self.generated
            self.created_job_ids = self.store.enqueue_many(
                entries,
                data_root=Path(self.data_root.text()).expanduser(),
                batch_name=self.batch_name.text(),
                recipe=recipe,
            )
            self.accept()
        except (ValueError, OSError) as exc:
            self.count_label.setText(str(exc))

    def choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, "选择数据根目录", self.data_root.text())
        if path:
            self.data_root.setText(path)

    def save_recipe(self):
        path, _ = QFileDialog.getSaveFileName(self, "保存独立扫描配置", "", "JSON (*.json)")
        if path:
            try:
                axes, errors, mode = self.specification()
                sweep_size(axes, errors, mode)
                payload = {
                    "base_project": self.config.input_dict(),
                    "axes": axes,
                    "errors_nm": errors,
                    "design": mode,
                    "batch_name": self.batch_name.text(),
                }
                atomic_write(Path(path), json.dumps(payload, ensure_ascii=False, indent=2))
            except (ValueError, OSError) as exc:
                self.count_label.setText(str(exc))

    def load_recipe(self):
        path, _ = QFileDialog.getOpenFileName(self, "载入扫描配置 / scan.json", "", "JSON (*.json)")
        if not path:
            return
        try:
            payload = json.loads(Path(path).read_text("utf-8"))
            config = ProjectConfig.model_validate(payload["base_project"])
            axes = payload["axes"]
            errors = payload["errors_nm"]
            mode = payload["design"]
            sweep_size(axes, errors, mode)
            self.config = config
            self.batch_name.setText(payload.get("batch_name", "microring"))
            self.mode.setCurrentIndex(self.mode.findData(mode))
            axis_map = {axis["parameter"]: axis for axis in axes}
            for i, key in enumerate(PARAMETERS):
                self.enabled[i].setChecked(key in axis_map)
                if key in axis_map:
                    for col, field in enumerate(("start", "stop", "step"), 2):
                        self.nominal.item(i, col).setText(str(axis_map[key][field]))
            for i, key in enumerate(ERROR_PATHS):
                values = errors.get(key, {"start": 0, "stop": 0, "step": 1})
                for col, field in enumerate(("start", "stop", "step"), 1):
                    self.errors.item(i, col).setText(str(values[field]))
            self.invalidate()
        except (ValueError, OSError, KeyError, TypeError) as exc:
            self.count_label.setText(str(exc))
