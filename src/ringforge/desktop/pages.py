"""Native editor pages. Signals carry edits; the session owns their meaning."""

import html
from importlib.resources import files

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QListWidget,
    QListWidgetItem,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ringforge.analysis import AnalysisOptions
from ringforge.desktop.widgets import SvgCanvas, button, canvas_card, card, field_row, label, scroll
from ringforge.plotting import PlotOptions


class EditorPage(QWidget):
    changed = Signal(str, str, object)

    def __init__(self):
        super().__init__()
        self.editors = {}

    def add_field(self, layout, section, key, title, value, unit="", text=False):
        row, edit = field_row(title, key, value, unit)
        self.editors[(section, key)] = edit

        def edited(content):
            value = content.strip() or None
            if not text and value is not None:
                try:
                    number = float(value)
                    value = int(number) if number.is_integer() else number
                except ValueError:
                    pass
            self.changed.emit(section, key, value)

        edit.textChanged.connect(edited)
        layout.addWidget(row)
        return edit

    def load(self, config):
        for (section, key), edit in self.editors.items():
            with QSignalBlocker(edit):
                value = config[section].get(key)
                edit.setText("" if value is None else str(value))


class GeometryPage(EditorPage):
    shape_changed = Signal(str)
    width_mode_changed = Signal(str)
    view_changed = Signal()

    def __init__(self, config):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        parameter_card, parameters = card("几何参数")
        tabs = QTabWidget()
        geometry_form, variation_form = QWidget(), QWidget()
        geometry_layout, variation_layout = QVBoxLayout(geometry_form), QVBoxLayout(variation_form)
        geometry_layout.setContentsMargins(2, 12, 2, 6)
        variation_layout.setContentsMargins(2, 12, 2, 6)
        self.shape = QComboBox()
        self.shape.setObjectName("shape")
        for name, value in (
            ("标准圆环", "circle"),
            ("椭圆环", "ellipse"),
            ("跑道形", "racetrack"),
            ("旧版角度变宽", "width_modulated"),
        ):
            self.shape.addItem(name, value)
        self.shape.currentIndexChanged.connect(
            lambda: self.shape_changed.emit(self.shape.currentData())
        )
        geometry_layout.addWidget(label("结构类型", "fieldLabel"))
        geometry_layout.addWidget(self.shape)
        geometry_layout.addWidget(label("线宽分布", "fieldLabel"))
        self.width_mode = QComboBox()
        self.width_mode.setObjectName("width_mode")
        self.width_mode.currentIndexChanged.connect(
            lambda: self.width_mode_changed.emit(self.width_mode.currentData())
        )
        geometry_layout.addWidget(self.width_mode)
        for key, title, unit in (
            ("radius_um", "半径 R / 椭圆短半轴 / 跑道弯道半径", "µm"),
            ("straight_length_um", "跑道每条直段长度 Lc", "µm"),
            ("width_nm", "耦合区宽度 Wc", "nm"),
            ("gap_nm", "耦合间隙 g", "nm"),
            ("bus_width_nm", "总线宽度", "nm"),
            ("axis_ratio", "轴比 ρ", ""),
            ("delta_width_nm", "增宽 ΔW", "nm"),
            ("shape_factor", "分布指数 p", ""),
            ("coupling_length_um", "每个耦合区固定线宽平台长度", "µm"),
            ("bus_extension_um", "总线外延", "µm"),
            ("samples", "轮廓采样点数（4 的倍数）", ""),
        ):
            self.add_field(
                geometry_layout, "geometry", key, title, config["geometry"].get(key), unit
            )
        geometry_layout.addStretch()
        for key, title in (
            ("cd_bias_nm", "CD 总宽偏差"),
            ("etch_bias_nm", "刻蚀偏差"),
            ("silicon_bias_nm", "顶硅偏差"),
            ("gap_bias_nm", "额外间隙偏差"),
        ):
            self.add_field(
                variation_layout, "variation", key, title, config["variation"][key], "nm"
            )
        variation_layout.addWidget(
            label(
                "固定中心线：实际间隙 = 名义间隙 − CD 偏差 + 额外间隙偏差。名义参数保持不变。",
                "muted",
            )
        )
        variation_layout.addStretch()
        tabs.addTab(scroll(geometry_form), "几何")
        tabs.addTab(scroll(variation_form), "制造扰动")
        parameters.addWidget(tabs)
        parameter_card.setMinimumWidth(230)
        splitter.addWidget(parameter_card)
        self.canvas = SvgCanvas("geometry_canvas")
        self.width_canvas = SvgCanvas("width_canvas")
        self.plot_tabs = QTabWidget()
        center_card, center = canvas_card("结构预览", self.canvas, self.active_canvas)
        controls = QHBoxLayout()
        self.view = QComboBox()
        self.view.addItem("XY 俯视图", "top")
        self.view.addItem("XZ 截面", "section")
        self.centerline = QCheckBox("显示中心线")
        self.centerline.setChecked(True)
        self.view.currentIndexChanged.connect(lambda *_: self.view_changed.emit())
        self.centerline.toggled.connect(lambda *_: self.view_changed.emit())
        controls.addWidget(self.view)
        controls.addStretch()
        controls.addWidget(self.centerline)
        center.insertLayout(1, controls)
        center.removeWidget(self.canvas)
        self.plot_tabs.addTab(self.canvas, "结构")
        self.plot_tabs.addTab(self.width_canvas, "线宽曲线")
        center.insertWidget(3, self.plot_tabs, 1)
        self.metrics = label("中心线周长 —    最小间隙 —", "muted")
        self.fingerprint = label("配置指纹 · 待生成", "muted")
        center.addWidget(self.metrics)
        center.addWidget(self.fingerprint)
        splitter.addWidget(center_card)
        inspector, inspect_layout = card("结构检查与求解器")
        self.checks = label("生成后自动检查边界、间隙和局部曲率。")
        inspect_layout.addWidget(self.checks)
        inspect_layout.addWidget(label("工艺 DRC：未接入代工厂规则", "muted"))
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        inspect_layout.addWidget(line)
        self.process = label("")
        inspect_layout.addWidget(self.process)
        self.solver_label = label("Lumerical FDTD\nWindows 工作站 · 未连接", "cardTitle")
        inspect_layout.addWidget(self.solver_label)
        inspect_layout.addWidget(
            label("在仿真队列连接基准模板。模板兼容性、模式和收敛仍需工作站验收。", "muted")
        )
        inspect_layout.addStretch()
        inspector.setMinimumWidth(190)
        splitter.addWidget(inspector)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([250, 640, 205])
        layout.addWidget(splitter)
        self.load(config)

    def load(self, config):
        super().load(config)
        shape = config["geometry"]["shape"]
        with QSignalBlocker(self.shape):
            self.shape.setCurrentIndex(self.shape.findData(shape))
        mode = config["geometry"]["width_mode"]
        with QSignalBlocker(self.width_mode):
            self.width_mode.clear()
            self.width_mode.addItem("均匀线宽", "uniform")
            self.width_mode.addItem("分段弧长 sin²ᵖ", "segment_sine")
            if shape in ("circle", "ellipse"):
                self.width_mode.addItem("固定耦合区 · 平滑变宽", "coupling_smooth")
            if mode == "legacy_theta":
                self.width_mode.addItem("旧版角度公式（兼容）", "legacy_theta")
            self.width_mode.setCurrentIndex(self.width_mode.findData(mode))
        self.editors[("geometry", "axis_ratio")].setEnabled(shape in ("ellipse", "width_modulated"))
        self.editors[("geometry", "straight_length_um")].setEnabled(shape == "racetrack")
        self.editors[("geometry", "delta_width_nm")].setEnabled(mode != "uniform")
        self.editors[("geometry", "shape_factor")].setEnabled(mode != "uniform")
        self.editors[("geometry", "coupling_length_um")].setEnabled(mode == "coupling_smooth")

    def active_canvas(self):
        return self.width_canvas if self.plot_tabs.currentIndex() == 1 else self.canvas

    def show_result(self, bundle, svg):
        self.canvas.set_svg(svg)
        m = bundle["geometry"]["metrics"]
        self.metrics.setText(
            f"周长 {m['perimeter_um']:.3f} µm    最小曲率半径 "
            f"{m['min_curvature_radius_um']:.3f} µm    实际间隙 {m['min_gap_nm']:.2f} nm"
        )
        self.fingerprint.setText("SHA256 · " + bundle["config_hash"][:20])
        self.checks.setText(
            "\n\n".join(
                ("✓ " if row["status"] == "pass" else "· ") + row["name"] + "\n" + row["detail"]
                for row in bundle["geometry"]["validation"][:3]
            )
        )
        p = bundle["effective_config"]["process"]
        self.process.setText(
            f"实际工况 / {p['waveguide_type'].upper()}\n\n顶硅 {p['silicon_thickness_nm']:g} nm\n\n"
            f"刻蚀 {p['etch_depth_nm']:g} nm\n\n"
            f"Slab {p['silicon_thickness_nm'] - p['etch_depth_nm']:g} nm"
        )


class ProcessPage(EditorPage):
    restore_requested = Signal()
    template_fields = (
        "box_thickness_nm",
        "sidewall_angle_deg",
        "upper_cladding",
        "core_material",
    )

    def __init__(self, config):
        super().__init__()
        self.template_values = {}
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        editor, edit_layout = card("项目默认参数")
        tabs = QTabWidget()
        process_widget, optical_widget, simulation_widget = QWidget(), QWidget(), QWidget()
        process, optical, simulation = (
            QVBoxLayout(w) for w in (process_widget, optical_widget, simulation_widget)
        )
        self.add_field(
            process, "process", "platform", "工艺平台", config["process"]["platform"], text=True
        )
        self.waveguide = QComboBox()
        self.waveguide.addItem("Rib · 部分刻蚀", "rib")
        self.waveguide.addItem("Strip · 完全刻蚀", "strip")
        self.waveguide.currentIndexChanged.connect(
            lambda: self.changed.emit("process", "waveguide_type", self.waveguide.currentData())
        )
        process.addWidget(label("波导类型", "fieldLabel"))
        process.addWidget(self.waveguide)
        for key, title, unit in (
            ("silicon_thickness_nm", "顶硅厚度", "nm"),
            ("etch_depth_nm", "刻蚀深度", "nm"),
            ("box_thickness_nm", "BOX 厚度（模板读取）", "nm"),
            ("sidewall_angle_deg", "侧壁角（模板读取）", "°"),
        ):
            edit = self.add_field(process, "process", key, title, config["process"][key], unit)
            if key in self.template_fields:
                self._lock_template_field(edit)
        self.slab = label("", "statValue")
        self.slab.setObjectName("derived_slab")
        process.addWidget(self.slab)
        for key, title in (
            ("upper_cladding", "上包层材料（模板读取）"),
            ("core_material", "芯层材料库名称（模板读取）"),
        ):
            edit = self.add_field(process, "process", key, title, config["process"][key], text=True)
            self._lock_template_field(edit)
        process.addWidget(label("BOX、侧壁角与材料名称由基准模板自动读取，不可在此修改。", "muted"))
        process.addWidget(button("恢复初始默认值", self.restore_requested.emit))
        process.addStretch()
        self.add_field(optical, "optical", "band", "波段名称", config["optical"]["band"], text=True)
        self.polarization = QComboBox()
        self.polarization.addItems(["TE0", "TM0"])
        self.polarization.currentTextChanged.connect(
            lambda text: self.changed.emit("optical", "polarization", text)
        )
        optical.addWidget(label("目标模式", "fieldLabel"))
        optical.addWidget(self.polarization)
        for key, title in (
            ("wavelength_start_nm", "起始波长"),
            ("wavelength_stop_nm", "终止波长"),
            ("wavelength_center_nm", "中心波长"),
        ):
            self.add_field(optical, "optical", key, title, config["optical"][key], "nm")
        optical.addStretch()
        for key, title, unit in (
            ("mesh_accuracy", "网格精度", ""),
            ("simulation_time_ps", "仿真时间", "ps"),
            ("auto_shutoff", "Auto shutoff", ""),
            ("wavelength_points", "光谱采样点数", ""),
        ):
            self.add_field(simulation, "simulation", key, title, config["simulation"][key], unit)
        simulation.addWidget(
            label("3D · PML · Lumerical\n参数入队后冻结；在仿真队列连接模板并开始运行。", "muted")
        )
        simulation.addStretch()
        for title, widget in (
            ("工艺截面", process_widget),
            ("光学", optical_widget),
            ("FDTD 设置", simulation_widget),
        ):
            tabs.addTab(scroll(widget), title)
        edit_layout.addWidget(tabs)
        splitter.addWidget(editor)
        self.canvas = SvgCanvas("section_canvas")
        preview, preview_layout = canvas_card("工艺截面预览 / XZ", self.canvas)
        self.readiness = label("", "banner")
        preview_layout.addWidget(self.readiness)
        preview_layout.addWidget(
            label(
                "Slab = 顶硅 − 刻蚀。截面为示意，三维侧壁轮廓由适配器处理。\n保存位置：.ringforge/project.yaml",
                "muted",
            )
        )
        splitter.addWidget(preview)
        splitter.setSizes([390, 650])
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter)
        self.load(config)

    def _lock_template_field(self, edit):
        edit.setReadOnly(True)
        edit.setPlaceholderText("连接 FDTD 后从模板读取")
        edit.setToolTip("由基准模板自动读取，不允许在此修改")

    def show_template_process(self, values):
        self.template_values = dict(values)
        for key in self.template_fields:
            edit = self.editors.get(("process", key))
            if edit is None or key not in values:
                continue
            with QSignalBlocker(edit):
                value = values[key]
                edit.setText("" if value is None else str(value))
        self.readiness.setText(self._template_readiness_text())

    def _template_readiness_text(self):
        if self.template_values:
            values = self.template_values
            return (
                f"模板固定项：BOX {values.get('box_thickness_nm', '—')} nm · "
                f"侧壁 {values.get('sidewall_angle_deg', '—')}° · "
                f"{values.get('core_material', '—')} / {values.get('upper_cladding', '—')}"
            )
        return "BOX、侧壁角与材料名称由基准模板自动读取，连接 FDTD 后显示。"

    def load(self, config):
        super().load(config)
        if self.template_values:
            for key in self.template_fields:
                edit = self.editors.get(("process", key))
                if edit is not None and key in self.template_values:
                    with QSignalBlocker(edit):
                        value = self.template_values[key]
                        edit.setText("" if value is None else str(value))
        with QSignalBlocker(self.waveguide):
            self.waveguide.setCurrentIndex(
                self.waveguide.findData(config["process"]["waveguide_type"])
            )
        with QSignalBlocker(self.polarization):
            self.polarization.setCurrentText(config["optical"]["polarization"])
        self.update_derived(config)

    def update_derived(self, config):
        p = config["process"]
        try:
            value = float(p["silicon_thickness_nm"]) - float(p["etch_depth_nm"])
            self.slab.setText(f"Slab  {value:g} nm")
        except (ValueError, TypeError):
            self.slab.setText("Slab  —")
        self.readiness.setText(self._template_readiness_text())


class AnalysisPage(QWidget):
    requested = Signal()
    import_requested = Signal()
    refresh_requested = Signal()

    def __init__(self, catalog):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        selection, select_layout = card("光谱数据集")
        self.datasets = QListWidget()
        self.datasets.setObjectName("datasets")
        self.datasets.itemChanged.connect(self.selection_changed)
        select_layout.addWidget(self.datasets, 1)
        row = QHBoxLayout()
        row.addWidget(button("导入 CSV…", self.import_requested.emit))
        row.addWidget(button("刷新", self.refresh_requested.emit))
        select_layout.addLayout(row)
        select_layout.addWidget(label("谐振检测", "cardTitle"))
        self.prominence, self.separation = QDoubleSpinBox(), QDoubleSpinBox()
        self.prominence.setRange(0.01, 1)
        self.prominence.setSingleStep(0.01)
        self.prominence.setValue(0.18)
        self.prominence.setPrefix("显著度  ")
        self.separation.setRange(0.01, 1000)
        self.separation.setValue(6)
        self.separation.setSuffix(" nm")
        self.separation.setPrefix("最小间隔  ")
        self.prominence.valueChanged.connect(lambda *_: self.requested.emit())
        self.separation.valueChanged.connect(lambda *_: self.requested.emit())
        select_layout.addWidget(self.prominence)
        select_layout.addWidget(self.separation)
        select_layout.addWidget(
            label("历史数据保留原始工艺归属。Q 为采样估计，归一化与收敛尚待验证。", "muted")
        )
        selection.setMinimumWidth(240)
        splitter.addWidget(selection)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        self.canvas = SvgCanvas("analysis_canvas")
        plot, plot_layout = canvas_card("端口传输光谱", self.canvas)
        controls = QHBoxLayout()
        self.scale = QComboBox()
        self.scale.addItem("原始导出功率 · 线性", "linear")
        self.scale.addItem("各通道相对最大值 · dB", "relative_db")
        self.scale.currentIndexChanged.connect(lambda *_: self.requested.emit())
        controls.addWidget(self.scale)
        self.minimum_row, self.minimum = field_row("波长下限 / nm", "wavelength_min", None)
        self.maximum_row, self.maximum = field_row("波长上限 / nm", "wavelength_max", None)
        self.minimum.setPlaceholderText("完整范围")
        self.maximum.setPlaceholderText("完整范围")
        self.minimum.editingFinished.connect(self.requested.emit)
        self.maximum.editingFinished.connect(self.requested.emit)
        controls.addWidget(self.minimum_row)
        controls.addWidget(self.maximum_row)
        controls.addWidget(button("重置", self.reset_window))
        plot_layout.insertLayout(1, controls)
        self.statistics = label("请选择光谱数据。", "cardTitle")
        plot_layout.addWidget(self.statistics)
        lower = QTabWidget()
        self.table = QTableWidget(0, 6)
        self.table.setObjectName("resonances")
        self.table.setHorizontalHeaderLabels(
            ["数据集", "λ / nm", "FWHM / nm", "采样 Q", "线宽采样间隔", "分辨率"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().hide()
        self.quality, self.source = QTextBrowser(), QTextBrowser()
        lower.addTab(self.table, "谐振采样估计")
        lower.addTab(self.quality, "质量说明")
        lower.addTab(self.source, "来源与指纹")
        vertical = QSplitter(Qt.Orientation.Vertical)
        vertical.addWidget(plot)
        vertical.addWidget(lower)
        vertical.setStretchFactor(0, 3)
        vertical.setStretchFactor(1, 1)
        vertical.setSizes([500, 230])
        content_layout.addWidget(vertical)
        splitter.addWidget(content)
        splitter.setSizes([260, 800])
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter)
        self.populate(catalog)

    def selected_ids(self):
        return [
            self.datasets.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.datasets.count())
            if self.datasets.item(i).checkState() == Qt.CheckState.Checked
        ]

    def populate(self, catalog, selected=None):
        if selected is None:
            selected = self.selected_ids()
        if not selected and catalog.datasets:
            selected = [
                next(
                    (s.id for s in catalog.datasets.values() if s.label.startswith("C-band")),
                    next(iter(catalog.datasets)),
                )
            ]
        with QSignalBlocker(self.datasets):
            self.datasets.clear()
            for spectrum in catalog.datasets.values():
                s = spectrum.summary()
                item = QListWidgetItem(
                    f"{s['label']}\n{s['wavelength_min_nm']:g}–{s['wavelength_max_nm']:g} nm · {s['samples']} 点"
                )
                item.setData(Qt.ItemDataRole.UserRole, s["id"])
                item.setToolTip(s["source"])
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(
                    Qt.CheckState.Checked if s["id"] in selected else Qt.CheckState.Unchecked
                )
                self.datasets.addItem(item)

    def selection_changed(self, item):
        if len(self.selected_ids()) > 6:
            with QSignalBlocker(self.datasets):
                item.setCheckState(Qt.CheckState.Unchecked)
            self.statistics.setText("一次最多比较 6 组光谱。")
            return
        self.requested.emit()

    def options(self):
        options = AnalysisOptions(
            prominence_fraction=self.prominence.value(), min_separation_nm=self.separation.value()
        )
        plot = PlotOptions(
            scale=self.scale.currentData(),
            wavelength_min_nm=self.minimum.text().strip() or None,
            wavelength_max_nm=self.maximum.text().strip() or None,
        )
        return options, plot

    def reset_window(self):
        self.minimum.clear()
        self.maximum.clear()
        self.requested.emit()

    def show_results(self, results, svg):
        self.canvas.set_svg(svg)
        first = results[0]
        fsr = f"{first['mean_fsr_nm']:.3f} nm" if first["mean_fsr_nm"] is not None else "—"
        self.statistics.setText(
            f"首个数据集：{first['resonance_count']} 个谐振    FSR {fsr}    "
            f"采样间隔 {first['sample_step_median_nm']:.4g} nm    Loaded Q：待验证"
        )
        rows = [(result, row) for result in results for row in result["resonances"]]
        self.table.setRowCount(len(rows))
        for index, (result, row) in enumerate(rows):
            values = [
                result["dataset"]["label"],
                row["wavelength_nm"],
                row["fwhm_nm"],
                row["sampled_q"],
                row["samples_per_linewidth"],
                "采样估计" if row["resolved"] else "采样不足",
            ]
            for col, value in enumerate(values):
                text = f"{value:.4f}" if isinstance(value, float) else str(value or "—")
                item = QTableWidgetItem(text)
                if not row["resolved"] and col == 5:
                    item.setForeground(QColor("#aa7c46"))
                self.table.setItem(index, col, item)
        self.quality.setHtml(
            "".join(
                "<h3>"
                + html.escape(r["dataset"]["label"])
                + "</h3><ul>"
                + "".join("<li>" + html.escape(x) + "</li>" for x in r["quality_flags"])
                + "</ul>"
                for r in results
            )
        )
        self.source.setPlainText(
            "\n\n".join(
                r["dataset"]["label"]
                + "\n"
                + r["dataset"]["source"]
                + "\nSHA256 "
                + r["dataset"]["sha256"]
                for r in results
            )
        )

    def clear_results(self, message):
        self.canvas.message(message)
        self.statistics.setText(message)
        self.table.setRowCount(0)
        self.quality.clear()
        self.source.clear()


class DocsPage(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        tabs = QTabWidget()
        for key, title in (
            ("quickstart", "快速入门"),
            ("benchmarks", "C 波段基准库"),
            ("orthogonal", "L25 正交工况"),
            ("width_lhs", "非均匀线宽 LHS"),
            ("sweeps", "型号与误差扫描"),
            ("fdtd_queue", "FDTD 自动排队接入"),
            ("interfaces", "输入输出与 Windows 接入"),
            ("architecture", "架构与版本范围"),
        ):
            browser = QTextBrowser()
            browser.setOpenExternalLinks(False)
            browser.setMarkdown(files("ringforge").joinpath(f"guide/{key}.md").read_text("utf-8"))
            tabs.addTab(browser, title)
        layout.addWidget(tabs)
