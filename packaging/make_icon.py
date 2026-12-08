"""Render the RingForge SVG mark into a multi-size Windows .ico file."""

from pathlib import Path

from PIL import Image
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parent.parent
SVG = ROOT / "src" / "ringforge" / "desktop" / "assets" / "icon.svg"
PNG = Path(__file__).with_name("ringforge.png")
ICO = Path(__file__).with_name("ringforge.ico")


def main():
    app = QGuiApplication.instance() or QGuiApplication([])
    size = 256
    image = QImage(QSize(size, size), QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(str(SVG)).render(painter)
    painter.end()
    image.save(str(PNG), "PNG")

    source = Image.open(PNG).convert("RGBA")
    source.save(ICO, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    del app
    print(f"wrote {ICO}")


if __name__ == "__main__":
    main()
