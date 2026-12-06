"""Frozen C-band 3×2 pilot geometries and their explicit fabrication corners."""

import json
import os
import tempfile
from importlib.resources import files
from pathlib import Path

import yaml

from ringforge import __version__
from ringforge.config import atomic_write
from ringforge.exports import geometry_bundle
from ringforge.models import ProjectConfig
from ringforge.plotting import render_geometry, render_width_profile


def pilot_manifest() -> dict:
    return json.loads(
        files("ringforge").joinpath("library/cband_3x2/manifest.json").read_text("utf-8")
    )


def pilot_config(design_id: str) -> ProjectConfig:
    manifest = pilot_manifest()
    case = next((case for case in manifest["designs"] if case["id"] == design_id), None)
    if case is None:
        raise ValueError(f"未知基准设计 {design_id}；可选 D01–D06")
    root = files("ringforge").joinpath("library/cband_3x2")
    data = yaml.safe_load(root.joinpath("shared.yaml").read_text("utf-8"))
    data["geometry"].update(
        yaml.safe_load(root.joinpath(case["file"]).read_text("utf-8"))["geometry"]
    )
    data["source_reference"] = manifest["suite_id"] + "/" + design_id
    return ProjectConfig.model_validate(data)


def export_pilot(output: Path) -> dict:
    """Atomically export 42 validated geometry cases; no solver or fabricated spectra."""
    output = output.resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError("基准导出目录必须不存在或为空，避免覆盖已有实验结果")
    output.parent.mkdir(parents=True, exist_ok=True)
    manifest = pilot_manifest()
    records = []
    with tempfile.TemporaryDirectory(prefix=".ringforge-pilot-", dir=output.parent) as staging:
        root = Path(staging) / "pilot"
        root.mkdir()
        for case in manifest["designs"]:
            nominal = pilot_config(case["id"])
            for corner in manifest["corners"]:
                data = nominal.input_dict()
                data["variation"].update(corner["variation"])
                config = ProjectConfig.model_validate(data)
                bundle = geometry_bundle(config)
                folder = root / case["directory"] / corner["directory"]
                folder.mkdir(parents=True)
                atomic_write(folder / "config.json", json.dumps(config.input_dict(), indent=2))
                bundle["benchmark"] = {
                    "suite_id": manifest["suite_id"],
                    "design_id": case["id"],
                    "corner_id": corner["id"],
                    "solver_executed": False,
                }
                atomic_write(
                    folder / "geometry.json", json.dumps(bundle, indent=2, allow_nan=False)
                )
                metrics = bundle["geometry"]["metrics"]
                atomic_write(
                    folder / "geometry_metrics.json", json.dumps(metrics, indent=2, allow_nan=False)
                )
                if corner["id"] == "P00":
                    (folder / "geometry.svg").write_bytes(
                        render_geometry(bundle["geometry"], config)
                    )
                    (folder / "width.svg").write_bytes(render_width_profile(bundle["geometry"]))
                records.append(
                    {
                        "design_id": case["id"],
                        "corner_id": corner["id"],
                        "config_hash": bundle["config_hash"],
                        "metrics": metrics,
                        "geometry_validated": True,
                        "solver_executed": False,
                    }
                )
        report = {
            "suite_id": manifest["suite_id"],
            "software_version": __version__,
            "band": "C-band",
            "wavelength_range_nm": [1530, 1565],
            "center_nm": 1550,
            "design_count": 6,
            "corner_count": 7,
            "geometry_case_count": len(records),
            "solver_executed": False,
            "fdtd_validated": False,
            "require_nominal_fdtd_validation_before_variations": True,
            "source_manifest": manifest,
            "cases": records,
        }
        atomic_write(
            root / "manifest.json",
            json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False),
        )
        if output.exists():
            output.rmdir()
        os.replace(root, output)
    return report
