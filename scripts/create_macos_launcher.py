"""Create a double-clickable development .app that uses this project's environment."""

import plistlib
import stat
import subprocess
import tempfile
from pathlib import Path

from ringforge import __version__


def main():
    root = Path(__file__).resolve().parents[1]
    app = root / "RingForge.app"
    binary = app / "Contents" / "MacOS" / "RingForge"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text(
        """#!/bin/zsh
RF_BIN_DIR="$(cd "$(dirname "$0")" && pwd)"
RF_PROJECT_DIR="$(cd "$RF_BIN_DIR/../../.." && pwd)"
cd "$RF_PROJECT_DIR" || exit 1
exec "$RF_PROJECT_DIR/.venv/bin/python" -m ringforge.desktop --workspace "$RF_PROJECT_DIR"
""",
        encoding="utf-8",
    )
    binary.chmod(binary.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    resources = app / "Contents" / "Resources"
    resources.mkdir(parents=True, exist_ok=True)
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer

    qt = QGuiApplication.instance() or QGuiApplication(["ringforge-icon", "-platform", "offscreen"])
    renderer = QSvgRenderer(str(root / "src/ringforge/desktop/assets/icon.svg"))
    with tempfile.TemporaryDirectory(prefix="ringforge-icon-") as temporary:
        iconset = Path(temporary) / "ringforge.iconset"
        iconset.mkdir()
        for size in (16, 32, 128, 256, 512):
            for scale in (1, 2):
                pixels = size * scale
                image = QImage(pixels, pixels, QImage.Format.Format_ARGB32)
                image.fill(0)
                painter = QPainter(image)
                renderer.render(painter, QRectF(0, 0, pixels, pixels))
                painter.end()
                suffix = "@2x" if scale == 2 else ""
                image.save(str(iconset / f"icon_{size}x{size}{suffix}.png"))
        subprocess.run(
            [
                "/usr/bin/iconutil",
                "-c",
                "icns",
                "-o",
                str(resources / "ringforge.icns"),
                str(iconset),
            ],
            check=True,
        )
    del qt
    with (app / "Contents" / "Info.plist").open("wb") as stream:
        plistlib.dump(
            {
                "CFBundleExecutable": "RingForge",
                "CFBundleName": "RingForge",
                "CFBundleDisplayName": "RingForge",
                "CFBundleIdentifier": "local.ringforge.desktop",
                "CFBundlePackageType": "APPL",
                "CFBundleShortVersionString": __version__,
                "NSHighResolutionCapable": True,
                "LSMinimumSystemVersion": "14.0",
                "CFBundleIconFile": "ringforge.icns",
            },
            stream,
        )
    print(app)


if __name__ == "__main__":
    main()
