"""Native file import and snapshot dialogs."""

import csv
import io
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
)

from ringforge.datasets import MAX_CSV_BYTES, ImportSpec
from ringforge.desktop.widgets import SvgCanvas, button, label


class ImportDialog(QDialog):
    def __init__(self, catalog, parent=None):
        super().__init__(parent)
        self.catalog, self.source, self.content = catalog, None, None
        self.dataset_id = None
        self.setWindowTitle("导入光谱 CSV")
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(16)
        layout.addWidget(
            label("选择文件并明确指定列、单位和 Drop 方向。原始文件单独保存。", "muted")
        )
        layout.addWidget(button("选择 CSV 文件…", self.choose_file))
        self.filename = label("尚未选择文件", "muted")
        layout.addWidget(self.filename)
        form = QFormLayout()
        form.setSpacing(12)
        self.wavelength, self.through, self.drop = QComboBox(), QComboBox(), QComboBox()
        self.wavelength.setObjectName("import_wavelength")
        self.through.setObjectName("import_through")
        self.drop.setObjectName("import_drop")
        self.unit, self.power, self.sign = QComboBox(), QComboBox(), QComboBox()
        for title, value in (("nm", "nm"), ("µm", "um"), ("m", "m")):
            self.unit.addItem(title, value)
        self.power.addItem("线性功率", "linear")
        self.power.addItem("dB（10 log₁₀ P）", "dB")
        self.sign.addItem("正向功率（×1）", 1)
        self.sign.addItem("负向监视器（×−1）", -1)
        for title, widget in (
            ("波长列", self.wavelength),
            ("波长单位", self.unit),
            ("Through 列", self.through),
            ("Drop 列", self.drop),
            ("功率单位", self.power),
            ("Drop 方向", self.sign),
        ):
            form.addRow(title, widget)
        layout.addLayout(form)
        self.error = label("", "bannerError")
        self.error.hide()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("导入")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("取消")
        buttons.accepted.connect(self.import_file)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def choose_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择光谱 CSV", "", "CSV (*.csv)")
        if path:
            try:
                self.load_file(Path(path))
            except (ValueError, OSError) as exc:
                self.show_error(str(exc))

    def load_file(self, path: Path):
        if path.stat().st_size > MAX_CSV_BYTES:
            raise ValueError("CSV 文件不能超过 2 MB")
        text = path.read_bytes().decode("utf-8")
        header = next(csv.reader(io.StringIO(text.lstrip("\ufeff"))), [])
        if len(header) < 2:
            raise ValueError("CSV 需要带表头，至少包含波长与一个功率通道")
        self.source, self.content = path, text
        self.filename.setText(path.name)
        for combo in (self.wavelength, self.through, self.drop):
            combo.clear()
            if combo is not self.wavelength:
                combo.addItem("不使用", None)
            for name in header:
                combo.addItem(name, name)
        wave = next(
            (h for h in header if "lambda" in h.lower() or "wavelength" in h.lower()), header[0]
        )
        through = next(
            (h for h in header if "through" in h.lower() and "db" not in h.lower()), header[1]
        )
        drop = next(
            (h for h in header if "drop_forward" in h or "corrected" in h),
            next((h for h in header if "drop" in h.lower()), None),
        )
        self.wavelength.setCurrentIndex(self.wavelength.findData(wave))
        self.through.setCurrentIndex(self.through.findData(through))
        self.drop.setCurrentIndex(max(0, self.drop.findData(drop)))
        self.error.hide()

    def show_error(self, text: str):
        self.error.setText(text)
        self.error.show()

    def import_file(self):
        try:
            if self.source is None:
                raise ValueError("请先选择 CSV 文件")
            spec = ImportSpec(
                filename=self.source.name,
                text=self.content,
                wavelength_column=self.wavelength.currentData(),
                through_column=self.through.currentData(),
                drop_column=self.drop.currentData(),
                wavelength_unit=self.unit.currentData(),
                power_unit=self.power.currentData(),
                drop_sign=self.sign.currentData(),
            )
            self.dataset_id = self.catalog.import_csv(spec).id
        except (ValueError, OSError) as exc:
            self.show_error(str(exc))
            return
        self.accept()


class SnapshotDialog(QDialog):
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.design_id = None
        self.setWindowTitle("设计快照")
        self.resize(540, 400)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.addWidget(
            label("配置、版本与实际几何同时归档。相同配置复用同一个设计 ID。", "muted")
        )
        self.entries = QListWidget()
        self.entries.setObjectName("snapshots")
        for design in store.designs():
            item = QListWidgetItem(
                f"{design['id']}\n{design['created_at']} · v{design['software_version']}"
            )
            item.setData(Qt.ItemDataRole.UserRole, design["id"])
            self.entries.addItem(item)
        if not self.entries.count():
            layout.addWidget(QLabel("还没有设计快照，请先保存设计。"))
        layout.addWidget(self.entries)
        layout.addWidget(button("载入所选快照", self.load_selected, "primary"))
        self.entries.itemDoubleClicked.connect(self.load_selected)

    def load_selected(self, *_):
        item = self.entries.currentItem()
        if item:
            self.design_id = item.data(Qt.ItemDataRole.UserRole)
            self.accept()


class BenchmarkDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        from ringforge.benchmarks import pilot_manifest

        self.manifest = pilot_manifest()
        self.design_id = "D01"
        self.setWindowTitle("基准几何库 · C-band 3×2")
        self.resize(1150, 760)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 22, 22, 22)
        layout.addWidget(
            label("三种中心线 × 两种线宽分布 · 同一目标周长 50.265482 µm", "cardTitle")
        )
        layout.addWidget(
            label(
                "C-band 1530–1565 nm · 中心 1550 nm · TE0 · Si/Etch/Slab = 220/130/90 nm · 间隙 180 nm",
                "muted",
            )
        )
        body = QHBoxLayout()
        self.table = QTableWidget(6, 3)
        self.table.setObjectName("benchmark_table")
        self.table.setHorizontalHeaderLabels(["ID", "基准结构", "线宽 / nm"])
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(40)
        for row, case in enumerate(self.manifest["designs"]):
            for col, text in enumerate(
                [
                    case["id"],
                    case["label"],
                    f"{case['minimum_width_nm']}–{case['maximum_width_nm']}",
                ]
            ):
                self.table.setItem(row, col, QTableWidgetItem(text))
        self.table.currentCellChanged.connect(
            lambda row, col, _old_row, _old_col: self.select_case(row, col) if row >= 0 else None
        )
        self.table.setMinimumWidth(340)
        self.table.setMaximumWidth(410)
        body.addWidget(self.table)
        tabs = QTabWidget()
        self.canvas, self.width_canvas = (
            SvgCanvas("benchmark_geometry"),
            SvgCanvas("benchmark_width"),
        )
        tabs.addTab(self.canvas, "结构")
        tabs.addTab(self.width_canvas, "线宽曲线")
        body.addWidget(tabs, 1)
        layout.addLayout(body, 1)
        self.details = label("", "muted")
        layout.addWidget(self.details)
        layout.addWidget(
            label(
                "目前为几何基准：未执行 FDTD、模式或工艺验证。载入使用冻结的基准配置；修改后属于派生设计。",
                "muted",
            )
        )
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("关闭", self.reject))
        actions.addWidget(button("载入所选基准", self.accept, "primary"))
        layout.addLayout(actions)
        self.table.selectRow(0)
        self.select_case(0, 0)

    def select_case(self, row, col=0):
        from ringforge.benchmarks import pilot_config
        from ringforge.geometry import generate_geometry
        from ringforge.plotting import render_geometry, render_width_profile

        case = self.manifest["designs"][row]
        self.design_id = case["id"]
        config = pilot_config(self.design_id)
        geometry = generate_geometry(config.geometry)
        self.canvas.set_svg(render_geometry(geometry, config))
        self.width_canvas.set_svg(render_width_profile(geometry))
        g = config.geometry
        dimension = (
            f"a={g.radius_um * g.axis_ratio:.9f}, b={g.radius_um:.9f} µm"
            if g.shape == "ellipse"
            else f"R={g.radius_um:.9f} µm"
            + (f", 每条直段 {g.straight_length_um:g} µm" if g.shape == "racetrack" else "")
        )
        self.details.setText(
            f"{case['id']} / {case['name']}\n{dimension}\n"
            f"解析周长 {geometry['metrics']['analytic_perimeter_um']:.9f} µm；"
            f"离散误差 {geometry['metrics']['discretization_length_error_um'] * 1000:.4f} nm"
        )
