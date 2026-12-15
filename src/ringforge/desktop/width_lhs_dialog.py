"""Edit an LHS design, inspect geometry/width plots, then archive and queue."""

import json
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, Slot
from PySide6.QtWidgets import (
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QSpinBox,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ringforge.config import atomic_write
from ringforge.desktop.widgets import SvgCanvas, Task, button, label
from ringforge.exports import geometry_bundle
from ringforge.models import ProjectConfig
from ringforge.plotting import render_geometry, render_width_profile
from ringforge.width_designs import DESIGN, WidthLhsSpec, generate_width_designs


class WidthLhsDialog(QDialog):
    def __init__(self, config, store, parent=None):
        super().__init__(parent)
        self.setWindowTitle("非均匀线宽 LHS · 固定耦合区")
        self.resize(1220, 850)
        self.config, self.store = config, store
        self.generated = None
        self.created_job_ids = []
        self.generations = {"generate": 0, "plot": 0, "enqueue": 0}
        self.tasks, self.plot_cache = {}, {}
        self.pool = QThreadPool.globalInstance()
        self.enqueuing = False
        self.closed = False
        layout = QVBoxLayout(self)
        layout.addWidget(
            label("上下耦合区固定线宽，左右弯曲区平滑增宽；每行是一个名义型号。", "muted")
        )
        body = QSplitter(Qt.Orientation.Horizontal)
        self.editor = QWidget()
        form = QFormLayout(self.editor)
        self.fields = {}
        defaults = WidthLhsSpec().model_dump()
        defaults["coupling_width_nm"] = config.geometry.width_nm
        defaults["maximum_width_min_nm"] = min(4999, config.geometry.width_nm + 100)
        defaults["maximum_width_max_nm"] = min(5000, config.geometry.width_nm + 300)
        defaults["coupling_length_um"] = config.geometry.coupling_length_um or 1
        for key, title, low, high in (
            ("coupling_width_nm", "固定耦合区 / 最细线宽 (nm)", 100, 5000),
            ("maximum_width_min_nm", "最粗线宽采样下限 (nm)", 100, 5000),
            ("maximum_width_max_nm", "最粗线宽采样上限 (nm)", 100, 5000),
            ("shape_factor_min", "过渡指数 p 下限", 1, 8),
            ("shape_factor_max", "过渡指数 p 上限", 1, 8),
            ("coupling_length_um", "每个耦合区平台长度 (µm)", 0.001, 1000),
            ("max_slope_nm_per_um", "最大允许变化率 (nm/µm)", 0.001, 100000),
        ):
            edit = QDoubleSpinBox()
            edit.setDecimals(3)
            edit.setRange(low, high)
            edit.setValue(defaults[key])
            edit.setObjectName(key)
            self.fields[key] = edit
            form.addRow(title, edit)
        for key, title, low, high in (
            ("count", "型号数量", 1, 128),
            ("seed", "随机种子", 0, 2**31 - 1),
        ):
            edit = QSpinBox()
            edit.setRange(low, high)
            edit.setValue(defaults[key])
            edit.setObjectName(key)
            self.fields[key] = edit
            form.addRow(title, edit)
        form.addRow(label("LHS 无步长：直接设置范围与组数；上下限相同表示固定值。", "muted"))
        form.addRow(label("p 越大，增宽越集中在弯曲区中部。圆环 / 椭圆环支持此方案。", "muted"))
        self.batch_name = QLineEdit("width_lhs")
        self.data_root = QLineEdit(str(store.workspace / "data"))
        form.addRow("批次名称", self.batch_name)
        form.addRow("数据根目录", self.data_root)
        form.addRow(button("选择数据目录…", self.choose_folder))
        form.addRow(button("载入设计配置…", self.load_recipe))
        form.addRow(button("保存设计配置…", self.save_recipe))
        self.generate_button = button("LHS 生成并检查", self.generate_preview, "primary")
        form.addRow(self.generate_button)
        body.addWidget(self.editor)
        right = QSplitter(Qt.Orientation.Vertical)
        plots = QTabWidget()
        self.canvas = SvgCanvas("width_lhs_geometry")
        self.width_canvas = SvgCanvas("width_lhs_profile")
        plots.addTab(self.canvas, "几何预览（滚轮缩放 / 拖动平移）")
        plots.addTab(self.width_canvas, "线宽曲线")
        right.addWidget(plots)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(
            ["型号", "最细 / nm", "最粗 / nm", "指数 p", "最大变化率\nnm/µm", "实际间隙 / nm"]
        )
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.currentCellChanged.connect(self.select_case)
        right.addWidget(self.table)
        right.setSizes([460, 250])
        body.addWidget(right)
        body.setStretchFactor(1, 1)
        body.setSizes([380, 820])
        layout.addWidget(body, 1)
        self.status = label("", "banner")
        layout.addWidget(self.status)
        layout.addWidget(
            label(
                "预览只做几何检查，不运行 FDTD。加入的是名义型号，制造误差可在后续扫描中展开。",
                "muted",
            )
        )
        actions = QHBoxLayout()
        self.enqueue_button = button("保存预览批次并加入队列", self.enqueue, "primary")
        self.enqueue_button.setEnabled(False)
        actions.addStretch()
        actions.addWidget(self.enqueue_button)
        actions.addWidget(button("关闭", self.reject))
        layout.addLayout(actions)
        for field in self.fields.values():
            field.valueChanged.connect(self.invalidate)
        self.invalidate()

    def specification(self):
        return WidthLhsSpec(**{key: edit.value() for key, edit in self.fields.items()})

    def invalidate(self, *_):
        self.generations["generate"] += 1
        self.generations["plot"] += 1
        self.generated = None
        self.plot_cache.clear()
        self.enqueue_button.setEnabled(False)
        self.table.setRowCount(0)
        for canvas in (self.canvas, self.width_canvas):
            canvas.message("设置范围后，点击「LHS 生成并检查」")
        try:
            spec = self.specification()
            self.status.setText(
                f"将生成 {spec.count} 个名义型号 = {spec.count} 项仿真任务；请先预览。"
            )
        except ValueError as exc:
            self.status.setText(str(exc))

    def start_task(self, kind, function):
        self.generations[kind] += 1
        token = self.generations[kind]
        task = Task(kind, token, function)
        task.signals.done.connect(self.task_done)
        task.signals.failed.connect(self.task_failed)
        self.tasks[(kind, token)] = task
        self.pool.start(task)

    def generate_preview(self):
        self.invalidate()
        try:
            spec = self.specification()
            config = self.config.model_copy(deep=True)
            self.status.setText(f"正在生成并检查 {spec.count} 个型号…")
            self.start_task("generate", lambda: generate_width_designs(config, spec))
        except ValueError as exc:
            self.status.setText(str(exc))

    @Slot(str, int, object)
    def task_done(self, kind, token, result):
        self.tasks.pop((kind, token), None)
        if self.closed or token != self.generations[kind]:
            return
        if kind == "generate":
            self.generated = result
            entries, recipe = result
            self.table.setRowCount(len(entries))
            for row, model in enumerate(recipe["models"]):
                p = model["parameters"]
                values = [
                    model["model_id"],
                    f"{p['coupling_width_nm']:.3f}",
                    f"{p['maximum_width_nm']:.3f}",
                    f"{p['shape_factor']:.4f}",
                    f"{p['max_slope_nm_per_um']:.2f}",
                    f"{entries[row][0].geometry.gap_nm:g}",
                ]
                for col, value in enumerate(values):
                    self.table.setItem(row, col, QTableWidgetItem(value))
            self.status.setText(
                f"{len(entries)} 个型号全部通过几何与变化率检查；点选各行预览，确认后入队。"
            )
            self.table.selectRow(0)
        elif kind == "plot":
            row, geometry_svg, width_svg = result
            self.plot_cache[row] = (geometry_svg, width_svg)
            self.canvas.set_svg(geometry_svg)
            self.width_canvas.set_svg(width_svg)
            self.enqueue_button.setEnabled(self.generated is not None)
        elif kind == "enqueue":
            self.created_job_ids = result
            self.enqueuing = False
            self.accept()

    @Slot(str, int, str)
    def task_failed(self, kind, token, message):
        self.tasks.pop((kind, token), None)
        if self.closed or token != self.generations[kind]:
            return
        self.status.setText(message)
        if kind == "enqueue":
            self.enqueuing = False
            self.editor.setEnabled(True)
            self.enqueue_button.setEnabled(self.generated is not None)

    def select_case(self, row, *_):
        if self.generated is None or not 0 <= row < len(self.generated[0]):
            return
        self.generations["plot"] += 1
        if row in self.plot_cache:
            a, b = self.plot_cache[row]
            self.canvas.set_svg(a)
            self.width_canvas.set_svg(b)
            self.enqueue_button.setEnabled(True)
            return
        self.enqueue_button.setEnabled(False)
        self.canvas.message("正在绘制所选型号…")
        self.width_canvas.message("正在绘制线宽曲线…")
        config = self.generated[0][row][0]

        def plot():
            geometry = geometry_bundle(config)["geometry"]
            return row, render_geometry(geometry, config), render_width_profile(geometry)

        self.start_task("plot", plot)

    def enqueue(self):
        if self.generated is None or self.enqueuing or not self.enqueue_button.isEnabled():
            return
        self.enqueuing = True
        self.editor.setEnabled(False)
        self.enqueue_button.setEnabled(False)
        self.status.setText("正在保存参数、采样记录、几何图和线宽曲线，并创建待运行任务…")
        entries, recipe = self.generated
        data_root = Path(self.data_root.text()).expanduser()
        batch_name = self.batch_name.text()
        self.start_task(
            "enqueue",
            lambda: self.store.enqueue_many(
                entries, recipe=recipe, data_root=data_root, batch_name=batch_name
            ),
        )

    def choose_folder(self):
        path = QFileDialog.getExistingDirectory(self, "选择数据根目录", self.data_root.text())
        if path:
            self.data_root.setText(path)

    def save_recipe(self):
        try:
            spec = self.specification()
            path, _ = QFileDialog.getSaveFileName(self, "保存 LHS 设计配置", "", "JSON (*.json)")
            if path:
                atomic_write(
                    Path(path),
                    json.dumps(
                        {
                            "design": DESIGN,
                            "base_project": self.config.input_dict(),
                            "specification": spec.model_dump(),
                            "batch_name": self.batch_name.text(),
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                )
                self.status.setText("设计配置已保存；包含基准参数、采样范围、组数与随机种子。")
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))

    def load_recipe(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "载入 LHS 设计配置 / scan.json", "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            payload = json.loads(Path(path).read_text("utf-8"))
            if payload.get("design") != DESIGN:
                raise ValueError("请选择非均匀线宽 LHS 设计配置")
            spec = WidthLhsSpec.model_validate(payload["specification"])
            config = ProjectConfig.model_validate(payload["base_project"])
            if spec.seed > self.fields["seed"].maximum():
                raise ValueError("此随机种子超出界面范围 0–2147483647")
            self.config = config
            for key, value in spec.model_dump().items():
                self.fields[key].setValue(value)
            self.batch_name.setText(payload.get("batch_name", "width_lhs"))
            self.invalidate()
        except (ValueError, OSError, KeyError, TypeError) as exc:
            self.status.setText(str(exc))

    def reject(self):
        if self.enqueuing:
            return
        self.closed = True
        super().reject()

    def closeEvent(self, event):
        if self.enqueuing:
            event.ignore()
        else:
            self.closed = True
            super().closeEvent(event)
