"""Native L25 recipe editor and exact 25/150-case preview."""

from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ringforge.desktop.widgets import button, label
from ringforge.experiments import (
    OrthogonalSpec,
    export_orthogonal_batch,
    generate_orthogonal_batch,
    orthogonal_baselines,
)
from ringforge.models import FACTOR_KEYS, ProjectConfig


class OrthogonalDialog(QDialog):
    def __init__(self, config: ProjectConfig, store, parent=None):
        super().__init__(parent)
        self.base = ProjectConfig.model_validate(config.input_dict())
        self.store, self.batch = store, None
        self.created_job_ids = []
        self.setWindowTitle("L25 正交工况 · 四因素 / 五水平")
        self.resize(1250, 860)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.addWidget(
            label("每个名义设计 25 组 · 每因素每水平 5 次 · 每对因素组合 1 次", "cardTitle")
        )
        layout.addWidget(
            label(
                "误差统一为 nm；半径名义值用 µm。线宽与边到边间隙独立设置，不叠加旧 CD 偏差。",
                "muted",
            )
        )
        controls = QHBoxLayout()
        controls.addWidget(QLabel("生成范围"))
        self.scope = QComboBox()
        self.scope.addItem("当前设计 · 25 组", "current")
        self.scope.addItem("六组基准形状 · 150 组", "pilot")
        controls.addWidget(self.scope)
        controls.addWidget(QLabel("线宽作用范围"))
        self.width_scope = QComboBox()
        self.width_scope.addItem("只改变环线宽", "ring_only")
        self.width_scope.addItem("环与总线同步改变", "ring_and_bus")
        controls.addWidget(self.width_scope)
        controls.addStretch()
        layout.addLayout(controls)
        preset = QHBoxLayout()
        self.outer, self.inner = QDoubleSpinBox(), QDoubleSpinBox()
        for box, value in ((self.outer, 5), (self.inner, 3)):
            box.setRange(0.001, 100000)
            box.setDecimals(3)
            box.setValue(value)
            box.setSuffix(" nm")
        preset.addWidget(QLabel("快速设置：最大误差 ±"))
        preset.addWidget(self.outer)
        preset.addWidget(QLabel("中间误差 ±"))
        preset.addWidget(self.inner)
        preset.addWidget(button("应用到四个因素", self.apply_preset))
        preset.addStretch()
        layout.addLayout(preset)
        self.factors = QTableWidget(4, 7)
        self.factors.setObjectName("factorLevels")
        self.factors.setHorizontalHeaderLabels(
            ["因素 / 名义单位", "名义值", *[f"水平 {i} / nm" for i in range(1, 6)]]
        )
        self.factors.verticalHeader().hide()
        self.factors.verticalHeader().setDefaultSectionSize(36)
        self.factors.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.factors.setMaximumHeight(190)
        g = self.base.geometry
        values = (g.radius_um, g.gap_nm, g.width_nm, self.base.process.etch_depth_nm)
        for row, (title, value) in enumerate(
            zip(("半径 / 短半轴 · µm", "耦合间隙 · nm", "环线宽 · nm", "刻蚀深度 · nm"), values)
        ):
            item = QTableWidgetItem(title)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.factors.setItem(row, 0, item)
            self.factors.setItem(row, 1, QTableWidgetItem(str(value)))
        layout.addWidget(self.factors)
        self.scope_note = label("", "muted")
        layout.addWidget(self.scope_note)
        order = QHBoxLayout()
        self.nominal_first = QCheckBox("先运行名义工况（已包含在 25 组内）")
        self.nominal_first.setChecked(True)
        self.randomize = QCheckBox("随机运行顺序")
        self.seed = QSpinBox()
        self.seed.setRange(0, 2147483647)
        self.seed.setValue(42)
        self.seed.setEnabled(False)
        order.addWidget(self.nominal_first)
        order.addWidget(self.randomize)
        order.addWidget(QLabel("随机种子"))
        order.addWidget(self.seed)
        order.addStretch()
        order.addWidget(button("生成 / 更新预览", self.generate_preview, "primary"))
        layout.addLayout(order)
        self.summary = label("尚未生成工况。", "muted")
        layout.addWidget(self.summary)
        self.preview = QTableWidget(0, 12)
        self.preview.setHorizontalHeaderLabels(
            [
                "设计 / 行号",
                "运行序号",
                "ΔR / nm",
                "Δgap / nm",
                "Δwidth / nm",
                "Δetch / nm",
                "R / µm",
                "gap / nm",
                "width / nm",
                "bus / nm",
                "etch / nm",
                "Slab / nm",
            ]
        )
        self.preview.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.preview.setShowGrid(False)
        self.preview.verticalHeader().hide()
        self.preview.verticalHeader().setDefaultSectionSize(36)
        self.preview.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.preview.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.preview, 1)
        self.message = label("", "bannerError")
        self.message.hide()
        layout.addWidget(self.message)
        actions = QHBoxLayout()
        actions.addWidget(label("生成与入队不会自动启动 FDTD。", "muted"))
        actions.addStretch()
        self.export_button = button("导出 CSV / JSON / 几何包…", self.choose_export)
        self.enqueue_button = button("将预览工况加入队列", self.enqueue, "primary")
        actions.addWidget(self.export_button)
        actions.addWidget(self.enqueue_button)
        actions.addWidget(button("关闭", self.reject))
        layout.addLayout(actions)
        self.factors.itemChanged.connect(self.invalidate)
        self.scope.currentIndexChanged.connect(self.scope_changed)
        self.width_scope.currentIndexChanged.connect(self.invalidate)
        self.nominal_first.toggled.connect(self.invalidate)
        self.randomize.toggled.connect(self.seed.setEnabled)
        self.randomize.toggled.connect(self.invalidate)
        self.seed.valueChanged.connect(self.invalidate)
        self.apply_preset()
        self.scope_changed()

    def invalidate(self, *_):
        self.batch = None
        self.preview.setRowCount(0)
        self.export_button.setEnabled(False)
        self.enqueue_button.setEnabled(False)
        self.summary.setText("参数已更新，请重新生成预览。")

    def show_message(self, text):
        self.message.setText(text)
        self.message.setVisible(bool(text))

    def apply_preset(self):
        self.invalidate()
        outer, inner = self.outer.value(), self.inner.value()
        if not 0 < inner < outer:
            self.show_message("快速设置要求 0 < 中间误差 < 最大误差。")
            return
        with QSignalBlocker(self.factors):
            for row in range(4):
                for column, value in enumerate((-outer, -inner, 0, inner, outer), 2):
                    self.factors.setItem(row, column, QTableWidgetItem(f"{value:g}"))
        self.show_message("")
        self.invalidate()

    def scope_changed(self, *_):
        item = self.factors.item(0, 1)
        enabled = self.scope.currentData() == "current"
        item.setFlags(
            item.flags() | Qt.ItemFlag.ItemIsEditable
            if enabled
            else item.flags() & ~Qt.ItemFlag.ItemIsEditable
        )
        self.scope_note.setText(
            "以当前形状和上表四个名义值生成 25 组；椭圆的半径指短半轴，跑道指弯道半径。"
            if enabled
            else "每个基准使用自己的半径和形状；间隙、环线宽、刻蚀及其余工艺 / 光学 / 仿真设置采用当前设计，共 150 组。"
        )
        self.invalidate()

    def generate_preview(self):
        self.invalidate()
        self.show_message("")
        try:
            data = self.base.input_dict()
            data["experiment"] = None
            values = [
                self.base.geometry.radius_um
                if row == 0 and self.scope.currentData() == "pilot"
                else float(self.factors.item(row, 1).text())
                for row in range(4)
            ]
            data["geometry"].update(radius_um=values[0], gap_nm=values[1], width_nm=values[2])
            data["process"]["etch_depth_nm"] = values[3]
            current = ProjectConfig.model_validate(data)
            baselines = orthogonal_baselines(current, pilot=self.scope.currentData() == "pilot")
            spec = OrthogonalSpec(
                levels_nm={
                    key: tuple(
                        float(self.factors.item(row, column).text()) for column in range(2, 7)
                    )
                    for row, key in enumerate(FACTOR_KEYS)
                },
                width_scope=self.width_scope.currentData(),
                nominal_first=self.nominal_first.isChecked(),
                random_seed=self.seed.value() if self.randomize.isChecked() else None,
            )
            batch = generate_orthogonal_batch(baselines, spec)
            self.preview.setRowCount(len(batch.cases))
            for row, case in enumerate(batch.cases):
                config, trace = case.config, case.config.experiment
                values = [
                    f"{trace.design_id} / L25-{trace.row:02d}",
                    trace.execution_order,
                    *[trace.offsets_nm[key] for key in FACTOR_KEYS],
                    config.geometry.radius_um,
                    config.geometry.gap_nm,
                    config.geometry.width_nm,
                    config.geometry.bus_width_nm,
                    config.process.etch_depth_nm,
                    config.process.slab_thickness_nm,
                ]
                for column, value in enumerate(values):
                    self.preview.setItem(
                        row,
                        column,
                        QTableWidgetItem(
                            f"{value:.9g}" if isinstance(value, float) else str(value)
                        ),
                    )
            self.batch = batch
            self.summary.setText(
                f"已生成 {len(batch.cases)} 组，几何检查通过；L25-13 是全零名义工况。批次 {batch.batch_id[:12]}"
            )
            self.export_button.setEnabled(True)
            self.enqueue_button.setEnabled(True)
        except (ValueError, TypeError, AttributeError) as exc:
            self.show_message(str(exc))

    def enqueue(self):
        if self.batch is None:
            return
        try:
            self.created_job_ids = self.store.enqueue_many(
                [(case.config, case.label) for case in self.batch.cases],
                batch_name="L25",
                recipe={
                    **self.batch.manifest(),
                    "models": [
                        {"model_id": name, "config": config.input_dict()}
                        for name, config in self.batch.baselines.items()
                    ],
                },
            )
            self.accept()
        except (ValueError, OSError) as exc:
            self.show_message(str(exc))

    def export_to(self, destination: Path):
        if self.batch is None:
            raise ValueError("请先生成工况预览")
        return export_orthogonal_batch(self.batch, destination)

    def choose_export(self):
        folder = QFileDialog.getExistingDirectory(self, "选择父目录（在其下创建新的 L25 批次目录）")
        if not folder or self.batch is None:
            return
        try:
            destination = Path(folder) / ("L25_" + self.batch.batch_id[:12])
            self.export_to(destination)
            self.show_message("已导出：" + str(destination))
        except (ValueError, OSError) as exc:
            self.show_message(str(exc))
