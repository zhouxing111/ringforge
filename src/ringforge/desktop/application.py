"""Native desktop entry point. Widgets call the Python domain directly."""

import argparse
import sys
from importlib.resources import files
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QThreadPool, QTimer, Slot
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ringforge import __version__
from ringforge.analysis import analyze_spectrum
from ringforge.config import default_config, load_config
from ringforge.desktop.dialogs import BenchmarkDialog, ImportDialog, SnapshotDialog
from ringforge.desktop.pages import AnalysisPage, DocsPage, GeometryPage, ProcessPage
from ringforge.desktop.queue_page import QueuePage
from ringforge.desktop.session import DesktopSession
from ringforge.desktop.theme import apply_theme
from ringforge.desktop.widgets import NavigationDelegate, Task, button, label
from ringforge.exports import geometry_bundle
from ringforge.models import ProjectConfig
from ringforge.plotting import render_geometry, render_spectra, render_width_profile

TITLES = [
    ("DESIGN & GEOMETRY", "几何工作台", "输入设计参数，生成并校验统一的微环轮廓。"),
    ("PROCESS & SIMULATION", "工艺与仿真配置", "编辑默认工艺和运行意图，未知信息保留为空。"),
    ("DATA & INSIGHT", "数据分析", "读取真实光谱，用同一套算法分析并导出图表。"),
    ("BUILD & CONNECT", "接口与文档", "本地使用指南、几何输入输出与 Windows 工作站接入。"),
    ("FDTD & QUEUE", "仿真队列", "连接 Windows 工作站，按基准模板串行生成工程、运行并回传结果。"),
]


def error_text(exc) -> str:
    if hasattr(exc, "errors"):
        return "；".join(".".join(map(str, e["loc"])) + ": " + e["msg"] for e in exc.errors())
    return str(exc)


class MainWindow(QMainWindow):
    def __init__(self, workspace: Path):
        super().__init__()
        self.session = DesktopSession(workspace)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.tasks = {}
        self.generations = {"geometry": 0, "analysis": 0}
        self.closing = False
        self.geometry_valid = False
        self.analysis_valid = False
        self.resize(1440, 940)
        self.setMinimumSize(1280, 800)
        self.setWindowIcon(QIcon(str(files("ringforge").joinpath("desktop/assets/icon.svg"))))
        self.geometry_timer, self.analysis_timer = QTimer(self), QTimer(self)
        for timer in (self.geometry_timer, self.analysis_timer):
            timer.setSingleShot(True)
            timer.setInterval(220)
        self.geometry_timer.timeout.connect(self.compute_geometry)
        self.analysis_timer.timeout.connect(self.compute_analysis)
        self.build_shell()
        self.build_menus()
        self.update_title()
        self.schedule_geometry()
        self.schedule_analysis()

    def build_shell(self):
        central = QWidget()
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(216)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 28, 16, 20)
        side.setSpacing(8)
        brand = QHBoxLayout()
        brand.setSpacing(8)
        mark = QLabel()
        mark.setPixmap(self.windowIcon().pixmap(32, 32))
        brand.addWidget(mark)
        brand.addWidget(label("RingForge", "brand"), 1)
        side.addLayout(brand)
        side.addWidget(label("微环设计与仿真", "sidebarText"))
        side.addSpacing(24)
        side.addWidget(label("工作空间", "brandCaption"))
        self.navigation = QListWidget()
        self.navigation.setObjectName("navigation")
        self.navigation.setAccessibleName("工作区导航")
        self.navigation.setItemDelegate(NavigationDelegate(self.navigation))
        self.navigation.setIconSize(QSize(22, 22))
        self.navigation.setSpacing(2)
        self.navigation.setFixedHeight(300)
        self.navigation.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        for index, (title, icon) in enumerate(
            (
                ("几何工作台", "geometry"),
                ("工艺与仿真", "process"),
                ("数据分析", "analysis"),
                ("接口与文档", "docs"),
                ("仿真队列", "queue"),
            )
        ):
            item = QListWidgetItem(
                QIcon(str(files("ringforge").joinpath(f"desktop/assets/nav-{icon}.svg"))), title
            )
            item.setSizeHint(QSize(0, 52))
            item.setToolTip(f"{TITLES[index][1]} · Ctrl+{index + 1}")
            self.navigation.addItem(item)
        side.addWidget(self.navigation)
        side.addStretch()
        project = QFrame()
        project.setObjectName("projectCard")
        project_box = QVBoxLayout(project)
        project_box.setContentsMargins(14, 14, 14, 14)
        project_box.setSpacing(6)
        project_box.addWidget(label("当前项目", "sidebarText"))
        self.project_name = label(self.session.store.root.name, "sidebarProject")
        self.project_name.setToolTip(str(self.session.store.root))
        project_box.addWidget(self.project_name)
        side.addWidget(project)
        side.addSpacing(8)
        side.addWidget(label(f"桌面客户端  ·  v{__version__}", "sidebarText"))
        outer.addWidget(sidebar)
        content = QWidget()
        body = QVBoxLayout(content)
        body.setContentsMargins(24, 24, 24, 20)
        body.setSpacing(20)
        heading = QHBoxLayout()
        title_box = QVBoxLayout()
        title_box.setSpacing(6)
        self.eyebrow = label("", "eyebrow")
        self.title = label("", "pageTitle")
        self.subtitle = label("", "muted")
        title_box.addWidget(self.eyebrow)
        title_box.addWidget(self.title)
        title_box.addWidget(self.subtitle)
        heading.addLayout(title_box, 1)
        self.snapshot_button = button("设计快照", self.show_snapshots)
        self.library_button = button("基准几何库", self.show_benchmarks)
        self.export_button = button("导出…", self.export_current)
        self.save_button = button("保存设计", self.save_current, "primary")
        heading.addWidget(self.library_button)
        heading.addWidget(self.snapshot_button)
        heading.addWidget(self.export_button)
        heading.addWidget(self.save_button)
        body.addLayout(heading)
        self.banner = label("", "banner")
        self.banner.hide()
        body.addWidget(self.banner)
        self.pages = QStackedWidget()
        self.geometry_page = GeometryPage(self.session.config)
        self.process_page = ProcessPage(self.session.config)
        self.analysis_page = AnalysisPage(self.session.catalog)
        self.docs_page = DocsPage()
        self.queue_page = QueuePage(self.session.store.root, lambda: self.session.validated())
        self.queue_page.datasets_changed.connect(self.refresh_datasets)
        self.queue_page.jobs_added.connect(self.orthogonal_jobs_added)
        self.queue_page.template_process.connect(self.apply_template_process)
        self.queue_page.connection_changed.connect(
            lambda connected: self.geometry_page.solver_label.setText(
                "Lumerical FDTD\nWindows 工作站 · " + ("已连接" if connected else "未连接")
            )
        )
        for page in (
            self.geometry_page,
            self.process_page,
            self.analysis_page,
            self.docs_page,
            self.queue_page,
        ):
            self.pages.addWidget(page)
        body.addWidget(self.pages, 1)
        outer.addWidget(content, 1)
        self.setCentralWidget(central)
        self.navigation.currentRowChanged.connect(self.navigate)
        self.geometry_page.changed.connect(self.edit_config)
        self.process_page.changed.connect(self.edit_config)
        self.geometry_page.shape_changed.connect(self.change_shape)
        self.geometry_page.width_mode_changed.connect(self.change_width_mode)
        self.geometry_page.view_changed.connect(self.schedule_geometry)
        self.process_page.restore_requested.connect(self.restore_defaults)
        self.analysis_page.requested.connect(self.schedule_analysis)
        self.analysis_page.import_requested.connect(self.import_spectrum)
        self.analysis_page.refresh_requested.connect(self.refresh_datasets)
        self.navigation.setCurrentRow(0)
        self.path_status = QLabel(str(self.session.store.root))
        self.statusBar().addWidget(self.path_status, 1)
        self.dirty_status = QLabel("配置已载入")
        self.statusBar().addPermanentWidget(self.dirty_status)

    def build_menus(self):
        def action(menu, title, callback, shortcut=None):
            item = QAction(title, self)
            if shortcut:
                item.setShortcut(shortcut)
            item.triggered.connect(lambda checked=False: callback())
            menu.addAction(item)
            return item

        file_menu = self.menuBar().addMenu("文件")
        action(file_menu, "打开工作区…", self.open_workspace, QKeySequence.StandardKey.Open)
        action(file_menu, "导入配置 YAML…", self.import_config)
        action(file_menu, "保存配置", lambda: self.save(False), QKeySequence.StandardKey.Save)
        action(file_menu, "保存设计快照", lambda: self.save(True), "Ctrl+Shift+S")
        file_menu.addSeparator()
        action(file_menu, "导出…", self.export_current, "Ctrl+E")
        action(file_menu, "导出配置 YAML…", self.export_config)
        action(file_menu, "导入光谱 CSV…", self.import_spectrum, "Ctrl+I")
        file_menu.addSeparator()
        action(file_menu, "关闭", self.close, QKeySequence.StandardKey.Close)
        view = self.menuBar().addMenu("视图")
        for index, (_, title, _) in enumerate(TITLES):
            action(
                view, title, lambda i=index: self.navigation.setCurrentRow(i), f"Ctrl+{index + 1}"
            )
        action(view, "适应绘图窗口", self.fit_current, "Ctrl+0")
        project = self.menuBar().addMenu("项目")
        action(project, "基准几何库 · C-band 3×2…", self.show_benchmarks, "Ctrl+B")
        action(project, "L25 正交工况…", self.queue_page.show_orthogonal, "Ctrl+L")
        action(project, "非均匀线宽 LHS · 预览 / 入队…", self.queue_page.show_width_lhs)
        action(project, "设计快照…", self.show_snapshots)
        action(project, "刷新光谱目录", self.refresh_datasets)
        help_menu = self.menuBar().addMenu("帮助")
        action(help_menu, "使用指南与接口", lambda: self.navigation.setCurrentRow(3))

    def navigate(self, index):
        if index < 0:
            return
        self.pages.setCurrentIndex(index)
        eyebrow, title, subtitle = TITLES[index]
        self.eyebrow.setText(eyebrow)
        self.title.setText(title)
        self.subtitle.setText(subtitle)
        self.snapshot_button.setVisible(index == 0)
        self.library_button.setVisible(index == 0)
        self.save_button.setVisible(index in (0, 1))
        self.save_button.setText("保存设计" if index == 0 else "保存配置")
        self.export_button.setVisible(index in (0, 1, 2))

    def orthogonal_jobs_added(self, count):
        self.navigation.setCurrentRow(4)
        self.notify(f"已加入 {count} 项仿真任务；连接 FDTD 后可开始排队运行。")

    def notify(self, message: str, error: bool = False):
        self.banner.setObjectName("bannerError" if error else "banner")
        self.banner.setText(message)
        self.banner.style().unpolish(self.banner)
        self.banner.style().polish(self.banner)
        self.banner.show()

    def update_title(self):
        mark = " *" if self.session.dirty else ""
        self.setWindowTitle(f"RingForge · {self.session.store.root.name}{mark}")
        if hasattr(self, "dirty_status"):
            self.dirty_status.setText(
                "● 有未保存的修改" if self.session.dirty else "✓ 配置已载入 / 保存"
            )

    @Slot(str, str, object)
    def edit_config(self, section, key, value):
        self.session.change(section, key, value)
        if section == "process":
            self.queue_page.confirmed.setChecked(False)
        self.update_title()
        self.process_page.update_derived(self.session.config)
        self.schedule_geometry()

    @Slot(dict)
    def apply_template_process(self, values):
        """Adopt template-owned process values without marking the form dirty."""
        if not values:
            return
        was_dirty = self.session.dirty
        for key in ("box_thickness_nm", "sidewall_angle_deg", "upper_cladding", "core_material"):
            if values.get(key) is not None:
                self.session.change("process", key, values[key])
        self.session.dirty = was_dirty
        self.process_page.show_template_process(values)
        self.process_page.update_derived(self.session.config)
        self.update_title()
        self.schedule_geometry()

    def change_shape(self, shape):
        if not shape:
            return
        geometry = self.session.config["geometry"]
        previous = geometry["width_mode"]
        mode = (
            "legacy_theta"
            if shape == "width_modulated"
            else ("segment_sine" if previous == "legacy_theta" else previous)
        )
        if mode == "coupling_smooth" and shape == "racetrack":
            mode = "segment_sine"
        self.session.change("geometry", "shape", shape)
        self.session.change(
            "geometry", "axis_ratio", 1.2 if shape in ("ellipse", "width_modulated") else 1
        )
        self.session.change("geometry", "width_mode", mode)
        if mode == "coupling_smooth" and not geometry.get("coupling_length_um"):
            self.session.change("geometry", "coupling_length_um", 1.0)
        delta = (
            (geometry["delta_width_nm"] or (200 if mode == "legacy_theta" else 300))
            if mode != "uniform"
            else 0
        )
        self.session.change("geometry", "delta_width_nm", delta)
        self.geometry_page.load(self.session.config)
        self.update_title()
        self.schedule_geometry()

    def change_width_mode(self, mode):
        if not mode:
            return
        geometry = self.session.config["geometry"]
        if geometry["shape"] == "width_modulated" and mode != "legacy_theta":
            self.session.change(
                "geometry", "shape", "circle" if geometry["axis_ratio"] == 1 else "ellipse"
            )
        self.session.change("geometry", "width_mode", mode)
        if mode == "coupling_smooth" and not geometry.get("coupling_length_um"):
            self.session.change("geometry", "coupling_length_um", 1.0)
        self.session.change(
            "geometry",
            "delta_width_nm",
            0 if mode == "uniform" else geometry["delta_width_nm"] or 300,
        )
        self.geometry_page.load(self.session.config)
        self.update_title()
        self.schedule_geometry()

    def load_benchmark(self, design_id):
        from ringforge.benchmarks import pilot_config

        self.session.config = pilot_config(design_id).input_dict()
        self.session.dirty = True
        self.reload_editors()
        self.navigation.setCurrentRow(0)
        self.notify(f"已载入 C-band 基准 {design_id}，尚未保存。修改后可另存为派生设计。")

    def show_benchmarks(self):
        dialog = BenchmarkDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted and self.may_replace():
            self.load_benchmark(dialog.design_id)

    def schedule_geometry(self):
        self.generations["geometry"] += 1
        self.geometry_valid = False
        self.geometry_page.checks.setText("正在更新结构检查…")
        self.geometry_timer.start()

    def compute_geometry(self):
        try:
            config = self.session.validated()
        except ValueError as exc:
            self.geometry_error(error_text(exc))
            return
        view = self.geometry_page.view.currentData()
        centerline = self.geometry_page.centerline.isChecked()

        def compute():
            bundle = geometry_bundle(config)
            effective = ProjectConfig.model_validate(bundle["effective_config"])
            svg = render_geometry(bundle["geometry"], effective, view=view, centerline=centerline)
            section = (
                svg
                if view == "section"
                else render_geometry(bundle["geometry"], effective, view="section")
            )
            return bundle, svg, section, render_width_profile(bundle["geometry"])

        self.start_task("geometry", compute)

    def schedule_analysis(self):
        self.generations["analysis"] += 1
        self.analysis_valid = False
        self.analysis_timer.start()

    def compute_analysis(self):
        ids = self.analysis_page.selected_ids()
        if not ids:
            self.analysis_page.clear_results("请选择一个或多个数据集。")
            return
        try:
            options, plot = self.analysis_page.options()
            spectra = [self.session.catalog.get(key) for key in ids]
        except (ValueError, KeyError) as exc:
            self.analysis_page.clear_results(error_text(exc))
            return

        def compute():
            return [analyze_spectrum(s, options) for s in spectra], render_spectra(spectra, plot)

        self.start_task("analysis", compute)

    def start_task(self, kind, function):
        generation = self.generations[kind]
        task = Task(kind, generation, function)
        task.signals.done.connect(self.task_done)
        task.signals.failed.connect(self.task_failed)
        self.tasks[(kind, generation)] = task
        self.pool.start(task)

    @Slot(str, int, object)
    def task_done(self, kind, generation, result):
        self.tasks.pop((kind, generation), None)
        if self.closing or generation != self.generations[kind]:
            return
        try:
            if kind == "geometry":
                bundle, svg, section, width_svg = result
                self.geometry_page.show_result(bundle, svg)
                self.process_page.canvas.set_svg(section)
                self.geometry_page.width_canvas.set_svg(width_svg)
                self.geometry_valid = True
                if self.banner.objectName() == "bannerError":
                    self.banner.hide()
            elif kind == "analysis":
                self.analysis_page.show_results(*result)
                self.analysis_valid = True
        except ValueError as exc:
            self.notify(str(exc), True)

    @Slot(str, int, str)
    def task_failed(self, kind, generation, message):
        self.tasks.pop((kind, generation), None)
        if self.closing or generation != self.generations[kind]:
            return
        if kind == "geometry":
            self.geometry_error(message)
        elif kind == "analysis":
            self.analysis_page.clear_results(message)

    def geometry_error(self, text):
        self.geometry_valid = False
        self.geometry_page.canvas.message("当前结构无法生成，请检查参数。")
        self.geometry_page.width_canvas.message("当前结构无法生成，请检查参数。")
        self.process_page.canvas.message("当前配置未通过校验。")
        self.geometry_page.checks.setText("检查未通过\n\n" + text)
        self.geometry_page.metrics.setText("当前结构无效")
        self.geometry_page.fingerprint.setText("当前参数未通过校验")
        self.notify(text, True)

    def save_current(self):
        self.save(self.pages.currentIndex() == 0)

    def save(self, snapshot=False) -> bool:
        try:
            design_id = self.session.save(snapshot)
        except (ValueError, OSError) as exc:
            self.notify(error_text(exc), True)
            return False
        self.update_title()
        self.notify("设计快照已保存 · " + design_id if design_id else "项目配置已保存。")
        return True

    def may_replace(self) -> bool:
        if not self.session.dirty:
            return True
        result = QMessageBox.question(
            self,
            "未保存的修改",
            "当前配置有未保存的修改，是否先保存？",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if result == QMessageBox.StandardButton.Cancel:
            return False
        return self.save(False) if result == QMessageBox.StandardButton.Save else True

    def show_snapshots(self):
        dialog = SnapshotDialog(self.session.store, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and self.may_replace():
            try:
                self.session.load_snapshot(dialog.design_id)
                self.reload_editors()
                self.notify("已载入快照；保存后成为项目默认配置。")
            except (ValueError, OSError) as exc:
                self.notify(error_text(exc), True)

    def reload_editors(self):
        self.geometry_page.load(self.session.config)
        self.process_page.load(self.session.config)
        if self.session.config["process"] != self.queue_page.store.settings().process_reference:
            self.queue_page.confirmed.setChecked(False)
        self.update_title()
        self.schedule_geometry()

    def restore_defaults(self):
        defaults = default_config().input_dict()
        self.session.config["experiment"] = None
        for section in ("process", "optical", "simulation"):
            self.session.config[section] = defaults[section]
        self.session.dirty = True
        self.reload_editors()
        self.notify("已恢复表单中的初始默认值，尚未保存。")

    def open_workspace(self):
        if self.queue_page.worker_alive:
            self.notify("请先在仿真队列断开 FDTD 连接，再切换工作区。", True)
            return
        path = QFileDialog.getExistingDirectory(
            self, "打开研究工作区", str(self.session.store.root)
        )
        if path and self.may_replace():
            try:
                session = DesktopSession(Path(path))
            except (ValueError, OSError) as exc:
                self.notify(error_text(exc), True)
                return
            self.generations["geometry"] += 1
            self.generations["analysis"] += 1
            self.session = session
            self.queue_page.store = self.queue_page.store.__class__(session.store.root)
            settings = self.queue_page.store.settings()
            for key, field in self.queue_page.fields.items():
                field.setText(str(getattr(settings, key)))
            for key, combo in self.queue_page.signs.items():
                combo.setCurrentIndex(combo.findData(getattr(settings, key)))
            self.queue_page.confirmed.setChecked(False)
            self.queue_page.refresh()
            self.project_name.setText(session.store.root.name)
            self.path_status.setText(str(session.store.root))
            self.reload_editors()
            self.analysis_page.populate(session.catalog, [])
            self.analysis_page.reset_window()
            self.notify("已打开工作区。")

    def import_config(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "导入项目配置", str(self.session.store.root), "YAML (*.yaml *.yml)"
        )
        if path and self.may_replace():
            try:
                config = load_config(Path(path))
                geometry_bundle(config)
            except Exception as exc:
                self.notify(error_text(exc), True)
                return
            self.session.config = config.input_dict()
            self.session.dirty = True
            self.reload_editors()
            self.notify("已载入配置，尚未保存到当前工作区。")

    def import_spectrum(self):
        dialog = ImportDialog(self.session.catalog, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.analysis_page.populate(self.session.catalog, [dialog.dataset_id])
            self.analysis_page.reset_window()
            self.navigation.setCurrentRow(2)
            self.notify("已导入光谱；原始文本、列映射与指纹已保留。")

    def refresh_datasets(self):
        try:
            self.session.catalog.refresh()
            self.analysis_page.populate(self.session.catalog)
            self.schedule_analysis()
            count = len(self.session.catalog.datasets)
            errors = self.session.catalog.errors
            self.notify(
                f"已读取 {count} 组光谱。"
                + (
                    f"有 {len(errors)} 个文件读取失败："
                    + "；".join(e["source"] + ": " + e["error"] for e in errors)
                    if errors
                    else ""
                ),
                bool(errors),
            )
        except (ValueError, OSError) as exc:
            self.notify(error_text(exc), True)

    def choose_export(self, name, filters):
        path, selected = QFileDialog.getSaveFileName(
            self, "导出", str(self.session.store.root / name), filters
        )
        if not path:
            return None
        suffix = selected.split("*.")[-1].rstrip(")").split()[0]
        target = Path(path)
        # The native dialog confirms overwrites; preserve an explicit extension instead of replacing it.
        return target if target.suffix else target.with_suffix("." + suffix)

    def export_current(self):
        try:
            if self.pages.currentIndex() == 2:
                self.analysis_page.options()
                path = self.choose_export(
                    "ringforge-spectra",
                    "SVG (*.svg);;PNG (*.png);;PDF (*.pdf);;分析 JSON (*.json);;谐振 CSV (*.csv)",
                )
                if path:
                    options, plot = self.analysis_page.options()
                    self.session.export_analysis(
                        path, self.analysis_page.selected_ids(), options, plot
                    )
            else:
                self.session.validated()
                path = self.choose_export(
                    "ringforge-geometry",
                    "坐标 JSON (*.json);;SVG (*.svg);;PNG (*.png);;PDF (*.pdf)",
                )
                if path:
                    view = (
                        "section"
                        if self.pages.currentIndex() == 1
                        else "width"
                        if self.geometry_page.plot_tabs.currentIndex() == 1
                        else self.geometry_page.view.currentData()
                    )
                    self.session.export_geometry(
                        path, view, self.geometry_page.centerline.isChecked()
                    )
            if path:
                self.notify("已导出：" + str(path))
        except (ValueError, OSError, KeyError) as exc:
            self.notify(error_text(exc), True)

    def export_config(self):
        try:
            path = self.choose_export("ringforge-project", "YAML (*.yaml)")
            if path:
                self.session.export_config(path)
                self.notify("已导出配置：" + str(path))
        except (ValueError, OSError) as exc:
            self.notify(error_text(exc), True)

    def fit_current(self):
        canvas = {
            0: self.geometry_page.active_canvas(),
            1: self.process_page.canvas,
            2: self.analysis_page.canvas,
        }.get(self.pages.currentIndex())
        if canvas:
            canvas.fit()

    def closeEvent(self, event):
        if not self.queue_page.shutdown_for_close():
            self.notify(
                "FDTD 仍在运行或断开中。可在仿真队列请求本轮结束后停止，完成后再关闭。", True
            )
            event.ignore()
            return
        if not self.may_replace():
            event.ignore()
            return
        self.closing = True
        self.geometry_timer.stop()
        self.analysis_timer.stop()
        self.pool.waitForDone(5000)
        event.accept()


def configure_application(app):
    """Keep the native white theme consistent with both light and dark OS settings."""
    app.setApplicationName("RingForge")
    app.setApplicationDisplayName("RingForge")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("RingForge")
    app.setWindowIcon(QIcon(str(files("ringforge").joinpath("desktop/assets/icon.svg"))))
    apply_theme(app)


def launch(workspace: Path) -> int:
    app = QApplication.instance() or QApplication(sys.argv[:1])
    configure_application(app)
    try:
        window = MainWindow(workspace)
    except Exception as exc:
        QMessageBox.critical(None, "工作区未能打开", error_text(exc))
        return 1
    window.show()
    return app.exec()


def main():
    parser = argparse.ArgumentParser(description="RingForge 原生桌面客户端")
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    args = parser.parse_args()
    raise SystemExit(launch(args.workspace))
