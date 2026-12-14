"""Material-inspired light roles for the native desktop, independent of OS appearance."""

from importlib.resources import files
from string import Template

from PySide6.QtGui import QColor, QFont, QPalette

COLORS = {
    "surface": "#ffffff",
    "surface_low": "#f8fafd",
    "surface_high": "#edf2fa",
    "on_surface": "#202124",
    "on_surface_variant": "#5f6368",
    "primary": "#1558d6",
    "primary_hover": "#104bb9",
    "primary_pressed": "#0d3f9d",
    "primary_container": "#e8f0fe",
    "on_primary_container": "#174ea6",
    "outline": "#747775",
    "outline_variant": "#dfe3e7",
    "disabled": "#f1f3f4",
    "on_disabled": "#747775",
    "error": "#b3261e",
    "error_container": "#fce8e6",
    "success": "#146c43",
    "success_container": "#e6f4ea",
}


def apply_theme(app):
    app.setStyle("Fusion")
    font = QFont()
    font.setFamilies(["Segoe UI", "Roboto", "Noto Sans", "PingFang SC", "Microsoft YaHei"])
    font.setPointSize(10)
    app.setFont(font)
    palette = QPalette()
    for role, token in {
        QPalette.ColorRole.Window: "surface",
        QPalette.ColorRole.WindowText: "on_surface",
        QPalette.ColorRole.Base: "surface",
        QPalette.ColorRole.AlternateBase: "surface_low",
        QPalette.ColorRole.Text: "on_surface",
        QPalette.ColorRole.Button: "surface",
        QPalette.ColorRole.ButtonText: "primary",
        QPalette.ColorRole.Highlight: "primary_container",
        QPalette.ColorRole.HighlightedText: "on_primary_container",
        QPalette.ColorRole.ToolTipBase: "on_surface",
        QPalette.ColorRole.ToolTipText: "surface",
        QPalette.ColorRole.PlaceholderText: "on_surface_variant",
        QPalette.ColorRole.Link: "primary",
    }.items():
        palette.setColor(role, QColor(COLORS[token]))
    for role in (
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
        QPalette.ColorRole.WindowText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(COLORS["on_disabled"]))
    app.setPalette(palette)
    assets = files("ringforge").joinpath("desktop/assets")
    # Quoted Qt URLs support spaces and non-ASCII installation directories.
    app.setStyleSheet(
        Template(assets.joinpath("style.qss").read_text("utf-8")).substitute(
            COLORS, assets=str(assets).replace("\\", "/")
        )
    )
