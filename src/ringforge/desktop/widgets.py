"""Reusable native controls and an SVG canvas with zoom and pan."""

from PySide6.QtCore import QByteArray, QObject, QRunnable, Qt, Signal, Slot
from PySide6.QtGui import QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QGraphicsSvgItem
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


class TaskSignals(QObject):
    done = Signal(str, int, object)
    failed = Signal(str, int, str)


class Task(QRunnable):
    def __init__(self, kind: str, generation: int, function):
        super().__init__()
        self.kind, self.generation, self.function = kind, generation, function
        self.signals = TaskSignals()

    @Slot()
    def run(self):
        try:
            value = self.function()
        except Exception as exc:
            self.signals.failed.emit(self.kind, self.generation, str(exc))
        else:
            self.signals.done.emit(self.kind, self.generation, value)


class SvgCanvas(QGraphicsView):
    def __init__(self, name: str):
        super().__init__()
        self.setObjectName(name)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setBackgroundBrush(Qt.GlobalColor.white)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMinimumSize(260, 220)
        self.svg_bytes = b""
        self.renderer = None
        self.item = None
        self.fitted = True
        self.message("正在生成图形…")

    def message(self, text: str):
        self.scene().clear()
        self.item = None
        self.svg_bytes = b""
        self.resetTransform()
        item = self.scene().addText(text)
        item.setDefaultTextColor(Qt.GlobalColor.darkGray)
        self.scene().setSceneRect(item.boundingRect())
        self.centerOn(item)

    def set_svg(self, content: bytes):
        self.scene().clear()
        if self.renderer:
            self.renderer.deleteLater()
        self.renderer = QSvgRenderer(QByteArray(content), self)
        if not self.renderer.isValid():
            raise ValueError("绘图输出不是有效 SVG")
        self.svg_bytes = content
        self.item = QGraphicsSvgItem()
        self.item.setSharedRenderer(self.renderer)
        self.scene().addItem(self.item)
        self.scene().setSceneRect(self.item.boundingRect())
        self.fit()

    def fit(self):
        if self.item:
            self.fitInView(self.item.boundingRect(), Qt.AspectRatioMode.KeepAspectRatio)
        self.fitted = True

    def zoom(self, factor: float):
        scale = self.transform().m11()
        if 0.05 < scale * factor < 80:
            self.scale(factor, factor)
            self.fitted = False

    def wheelEvent(self, event):
        self.zoom(1.15 if event.angleDelta().y() > 0 else 1 / 1.15)
        event.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.fitted:
            self.fit()


def label(text: str, name: str = "") -> QLabel:
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setWordWrap(True)
    return widget


def button(text: str, callback, name: str = "") -> QPushButton:
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.clicked.connect(lambda checked=False: callback())
    return widget


def card(title: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(18, 17, 18, 17)
    layout.setSpacing(12)
    layout.addWidget(label(title, "cardTitle"))
    return frame, layout


def scroll(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(widget)
    return area


def field_row(title: str, key: str, value, suffix: str = "") -> tuple[QWidget, QLineEdit]:
    box = QWidget()
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    layout.addWidget(label(title, "fieldLabel"))
    row = QHBoxLayout()
    edit = QLineEdit("" if value is None else str(value))
    edit.setObjectName(key)
    edit.setPlaceholderText("待确认" if value is None else "请输入数值")
    row.addWidget(edit)
    if suffix:
        unit = label(suffix, "unit")
        unit.setMinimumWidth(25)
        row.addWidget(unit)
    layout.addLayout(row)
    return box, edit


def canvas_card(title: str, canvas: SvgCanvas, active_canvas=None) -> tuple[QFrame, QVBoxLayout]:
    frame, layout = card(title)
    toolbar = QHBoxLayout()
    hint = label("滚轮缩放 · 拖动平移", "muted")
    hint.setWordWrap(False)
    toolbar.addWidget(hint)
    toolbar.addStretch()
    target = active_canvas or (lambda: canvas)
    toolbar.addWidget(button("−", lambda: target().zoom(1 / 1.2)))
    toolbar.addWidget(button("+", lambda: target().zoom(1.2)))
    toolbar.addWidget(button("适应窗口", lambda: target().fit()))
    layout.addLayout(toolbar)
    layout.addWidget(canvas, 1)
    return frame, layout
