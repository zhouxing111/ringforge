"""Desktop application state and file exports, independent of Qt widgets."""

import csv
import io
import json
from pathlib import Path

import yaml

from ringforge.analysis import AnalysisOptions, analyze_spectrum
from ringforge.config import atomic_write, config_hash
from ringforge.datasets import DatasetCatalog
from ringforge.exports import geometry_bundle
from ringforge.models import ProjectConfig
from ringforge.plotting import PlotOptions, render_geometry, render_spectra, render_width_profile
from ringforge.storage import ProjectStore


class DesktopSession:
    def __init__(self, workspace: Path):
        self.store = ProjectStore(workspace)
        self.catalog = DatasetCatalog(workspace)
        self.config = self.store.current().input_dict()
        self.revision = config_hash(self.validated())
        self.dirty = False

    def validated(self) -> ProjectConfig:
        return ProjectConfig.model_validate(self.config)

    def change(self, section: str, key: str, value):
        if self.config[section].get(key) != value:
            self.config["experiment"] = None
            self.config[section][key] = value
            self.dirty = True

    def save(self, snapshot: bool = False) -> str | None:
        config = self.validated()
        self.store.save(config, self.revision)
        self.revision = config_hash(config)
        self.dirty = False
        return self.store.snapshot(config) if snapshot else None

    def load_snapshot(self, design_id: str):
        design = self.store.design(design_id)
        if design is None:
            raise ValueError("找不到设计快照")
        self.config = design["config"]
        self.dirty = True

    def export_config(self, path: Path):
        atomic_write(
            path, yaml.safe_dump(self.validated().input_dict(), sort_keys=False, allow_unicode=True)
        )

    def export_geometry(self, path: Path, view: str = "top", centerline: bool = True):
        config = self.validated()
        bundle = geometry_bundle(config)
        fmt = path.suffix.lower().lstrip(".")
        if fmt == "json":
            atomic_write(path, json.dumps(bundle, ensure_ascii=False, indent=2, allow_nan=False))
        else:
            effective = ProjectConfig.model_validate(bundle["effective_config"])
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(
                render_width_profile(bundle["geometry"], fmt)
                if view == "width"
                else render_geometry(bundle["geometry"], effective, fmt, view, centerline)
            )

    def export_analysis(
        self, path: Path, ids: list[str], options: AnalysisOptions, plot: PlotOptions
    ):
        spectra = [self.catalog.get(key) for key in ids]
        if not spectra:
            raise ValueError("请先选择光谱数据集")
        fmt = path.suffix.lower().lstrip(".")
        results = [analyze_spectrum(spectrum, options) for spectrum in spectra]
        if fmt == "json":
            atomic_write(
                path,
                json.dumps(
                    {"results": results, "plot_options": plot.model_dump()},
                    ensure_ascii=False,
                    indent=2,
                    allow_nan=False,
                ),
            )
        elif fmt == "csv":
            stream = io.StringIO()
            writer = csv.writer(stream)
            writer.writerow(
                [
                    "dataset_id",
                    "source_sha256",
                    "resonance_nm",
                    "fwhm_nm",
                    "sampled_q_unvalidated",
                    "quality",
                ]
            )
            for result in results:
                for row in result["resonances"]:
                    writer.writerow(
                        [
                            result["dataset"]["id"],
                            result["dataset"]["sha256"],
                            row["wavelength_nm"],
                            row["fwhm_nm"],
                            row["sampled_q"],
                            row["quality"],
                        ]
                    )
            atomic_write(path, stream.getvalue())
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(render_spectra(spectra, plot, fmt))
