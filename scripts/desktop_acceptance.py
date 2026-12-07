"""Read-only native window smoke test and screenshots on the selected Qt platform."""

import argparse
import json
import sys
import time
from pathlib import Path

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from ringforge.desktop.application import MainWindow, configure_application
from ringforge.desktop.dialogs import BenchmarkDialog


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workspace", type=Path, default=Path.cwd())
    parser.add_argument("--output", type=Path, default=Path("artifacts"))
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    configure_application(app)
    window = MainWindow(args.workspace)
    window.show()
    args.output.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        app.processEvents()
        if window.geometry_valid and (window.analysis_valid or not window.session.catalog.datasets):
            break
        time.sleep(0.02)
    assert window.geometry_valid, window.banner.text()
    if window.session.catalog.datasets:
        assert window.analysis_valid, window.analysis_page.statistics.text()
    pages = ["geometry", "process", "analysis", "docs", "queue"]
    for index, name in enumerate(pages):
        window.navigation.setCurrentRow(index)
        app.processEvents()
        QTest.qWait(80)
        assert window.grab().save(str(args.output / f"desktop-{name}.png"))
    window.resize(1080, 720)
    app.processEvents()
    assert window.width() == 1080, window.minimumSizeHint()
    assert not window.session.dirty
    library = BenchmarkDialog(window)
    library.show()
    app.processEvents()
    for row in range(6):
        library.table.selectRow(row)
        app.processEvents()
        assert library.design_id == f"D{row + 1:02d}"
        assert library.canvas.svg_bytes and library.width_canvas.svg_bytes
    assert library.grab().save(str(args.output / "desktop-benchmark-library.png"))
    library.reject()
    report = {
        "platform": app.platformName(),
        "pages": pages,
        "native_geometry": window.geometry_valid,
        "native_analysis": window.analysis_valid,
        "datasets": len(window.session.catalog.datasets),
        "benchmark_previews": 6,
        "workspace_modified": window.session.dirty,
        "minimum_window": [window.width(), window.height()],
    }
    (args.output / "desktop-acceptance.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, indent=2))
    window.close()


if __name__ == "__main__":
    main()
