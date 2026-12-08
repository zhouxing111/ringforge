# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for the RingForge desktop client."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).parent
ICON = ROOT / "packaging" / "ringforge.ico"
VERSION = ROOT / "packaging" / "version_info.txt"

datas = collect_data_files("ringforge")

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    # Figure.savefig() imports these backends lazily, out of PyInstaller's sight.
    hiddenimports=[
        "matplotlib.backends.backend_svg",
        "matplotlib.backends.backend_pdf",
        "ringforge.solver_worker",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RingForge",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=str(ICON) if ICON.exists() else None,
    version=str(VERSION) if VERSION.exists() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="RingForge",
)
