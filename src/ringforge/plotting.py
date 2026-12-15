"""The single plotting implementation used by the desktop, CLI and Python API."""

import io
import os
import tempfile
import threading
from pathlib import Path
from typing import Literal

os.environ.setdefault("MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "ringforge-mpl"))
import matplotlib as mpl
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Polygon, Rectangle
from pydantic import Field, model_validator

from ringforge import __version__
from ringforge.datasets import Spectrum
from ringforge.models import Model, ProjectConfig

PLOT_LOCK = threading.RLock()
STYLE = {
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.labelcolor": "#5f6368",
    "text.color": "#3c4043",
    "xtick.color": "#5f6368",
    "ytick.color": "#5f6368",
    "axes.edgecolor": "#dadce0",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "svg.fonttype": "none",
    "pdf.fonttype": 42,
    "axes.titleweight": "medium",
}
PALETTE = ["#127c80", "#4c78a8", "#bd704e", "#8d6cab", "#6f9755", "#c18b32"]


class PlotOptions(Model):
    scale: Literal["linear", "relative_db"] = "linear"
    wavelength_min_nm: float | None = Field(default=None, gt=0)
    wavelength_max_nm: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def valid_window(self):
        if (
            self.wavelength_min_nm is not None
            and self.wavelength_max_nm is not None
            and self.wavelength_min_nm >= self.wavelength_max_nm
        ):
            raise ValueError("绘图波长下限必须小于上限")
        return self


def _finish(fig: Figure, fmt: str) -> bytes:
    if fmt not in ("svg", "png", "pdf"):
        raise ValueError("绘图格式仅支持 svg / png / pdf")
    stream = io.BytesIO()
    FigureCanvasAgg(fig)
    fig.savefig(
        stream,
        format=fmt,
        dpi=180,
        facecolor=fig.get_facecolor(),
        metadata={"Creator": f"RingForge {__version__}"},
    )
    return stream.getvalue()


def render_geometry(
    geometry: dict,
    project: ProjectConfig,
    fmt: str = "svg",
    view: Literal["top", "section"] = "top",
    centerline: bool = True,
) -> bytes:
    with PLOT_LOCK, mpl.rc_context(STYLE):
        fig = Figure(figsize=(8, 5.5), layout="constrained", facecolor="#ffffff")
        ax = fig.add_subplot()
        ax.set_facecolor("#ffffff")
        if view == "section":
            p = project.process
            width = project.geometry.width_nm
            span = max(width * 2, 1200)
            ax.add_patch(
                Rectangle(
                    (-span / 2, -120),
                    span,
                    120,
                    facecolor="#e6edf2",
                    edgecolor="#c4d0d9",
                    hatch="...",
                )
            )
            ax.add_patch(
                Rectangle(
                    (-span / 2, 0),
                    span,
                    p.slab_thickness_nm,
                    facecolor="#c2d8ff",
                    edgecolor="#1967d2",
                )
            )
            ax.add_patch(
                Rectangle(
                    (-width / 2, p.slab_thickness_nm),
                    width,
                    p.etch_depth_nm,
                    facecolor="#c2d8ff",
                    edgecolor="#1967d2",
                )
            )
            ax.text(
                0,
                p.silicon_thickness_nm + 35,
                f"Si {p.silicon_thickness_nm:g} nm  /  etch {p.etch_depth_nm:g} nm",
                ha="center",
                fontsize=10,
            )
            ax.text(
                0,
                -65,
                "BOX: "
                + (f"{p.box_thickness_nm:g} nm" if p.box_thickness_nm else "thickness unconfirmed"),
                ha="center",
                fontsize=9,
            )
            ax.set(
                xlim=(-span / 2, span / 2),
                ylim=(-125, p.silicon_thickness_nm + 110),
                xlabel="x (nm)",
                ylabel="z (nm)",
            )
            ax.set_title("Cross-section · sidewall profile not applied", fontsize=10, pad=15)
        else:
            for polygon in geometry["ring_polygons"]:
                ax.add_patch(
                    Polygon(
                        np.asarray(polygon) * 1e6, facecolor="#c2d8ff", edgecolor="none", zorder=3
                    )
                )
            for boundary in ("outer_boundary", "inner_boundary"):
                a = np.asarray(geometry[boundary]) * 1e6
                a = np.vstack([a, a[0]])
                ax.plot(a[:, 0], a[:, 1], color="#1967d2", lw=0.85, zorder=4)
            for polygon in geometry["bus_polygons"]:
                ax.add_patch(
                    Polygon(
                        np.asarray(polygon) * 1e6,
                        facecolor="#d3e3fd",
                        edgecolor="#5b78a3",
                        lw=0.8,
                        zorder=3,
                    )
                )
            if centerline:
                a = np.asarray(geometry["centerline"]) * 1e6
                a = np.vstack([a, a[0]])
                ax.plot(a[:, 0], a[:, 1], color="#6489b3", lw=0.6, ls=(0, (4, 4)), zorder=5)
            for name, point in geometry["ports"].items():
                x, y = np.array(point) * 1e6
                ax.annotate(
                    name.capitalize(),
                    (x, y),
                    xytext=(0, -16 if y < 0 else 12),
                    textcoords="offset points",
                    ha="center",
                    fontsize=8,
                    color="#667e8d",
                )
            radius = geometry["parameters"]["radius_um"]
            ax.plot([0, 0], [0, radius], lw=0.9, color="#9aabb5", ls=(0, (3, 3)))
            ax.scatter([0], [0], s=12, color="#8196a2", zorder=6)
            ax.annotate(
                f"R = {radius:g} µm",
                (0, radius * 0.45),
                xytext=(8, 0),
                textcoords="offset points",
                fontsize=9,
            )
            ax.autoscale_view()
            ax.margins(0.1, 0.19)
            ax.set_aspect("equal")
            ax.set(xlabel="x (µm)", ylabel="y (µm)")
        ax.grid(color="#e6ecf0", lw=0.65, zorder=0)
        ax.set_axisbelow(True)
        ax.tick_params(labelsize=8, length=0, pad=7)
        return _finish(fig, fmt)


def render_width_profile(geometry: dict, fmt: str = "svg") -> bytes:
    with PLOT_LOCK, mpl.rc_context(STYLE):
        fig = Figure(figsize=(8, 4.8), layout="constrained", facecolor="white")
        ax = fig.add_subplot()
        s = np.asarray(geometry["arclength_m"]) * 1e6
        width = np.asarray(geometry["width_profile_m"]) * 1e9
        perimeter = geometry["metrics"]["analytic_perimeter_um"]
        if geometry["parameters"]["width_mode"] == "coupling_smooth":
            half_length = geometry["parameters"]["coupling_length_um"] / 2
            for left, right in (
                (0, half_length),
                (perimeter / 2 - half_length, perimeter / 2 + half_length),
                (perimeter - half_length, perimeter),
            ):
                ax.axvspan(left, right, color="#d3e3fd", alpha=0.6)
            ax.plot([], [], color="#d3e3fd", lw=7, label="Fixed-width coupling regions")
            ax.legend(frameon=False, fontsize=8)
        ax.plot(np.r_[s, perimeter], np.r_[width, width[0]], color="#008577", lw=1.8)
        ax.set(xlabel="Centreline arclength s (µm)", ylabel="Ring width (nm)", xlim=(0, perimeter))
        ax.grid(color="#e9eef1", lw=0.7)
        ax.margins(y=0.15)
        if np.ptp(width) < 1e-8:
            ax.set_ylim(width[0] - 30, width[0] + 30)
        ax.set_title("Width profile · " + geometry["parameters"]["width_mode"], fontsize=10)
        return _finish(fig, fmt)


def render_spectra(
    spectra: list[Spectrum], options: PlotOptions | None = None, fmt: str = "svg"
) -> bytes:
    options = options or PlotOptions()
    if not 1 <= len(spectra) <= 6:
        raise ValueError("请选择 1–6 组数据绘图")
    with PLOT_LOCK, mpl.rc_context(STYLE):
        fig = Figure(figsize=(10.5, 4.9), layout="constrained", facecolor="white")
        ax = fig.add_subplot()
        for i, spectrum in enumerate(spectra):
            x = spectrum.wavelength_nm
            mask = np.ones(len(x), dtype=bool)
            if options.wavelength_min_nm is not None:
                mask &= x >= options.wavelength_min_nm
            if options.wavelength_max_nm is not None:
                mask &= x <= options.wavelength_max_nm
            if np.count_nonzero(mask) < 2:
                raise ValueError(f"{spectrum.label} 在所选波长窗口内不足两个样本")
            for channel, power in spectrum.channels.items():
                y = power.copy()
                if options.scale == "relative_db":
                    peak = float(np.max(power))
                    if peak <= 0:
                        raise ValueError("全零光谱无法进行相对 dB 归一化")
                    y = 10 * np.log10(np.maximum(y / peak, 1e-12))
                color = (
                    ("#367695" if channel == "through" else "#008577")
                    if len(spectra) == 1
                    else PALETTE[i]
                )
                label = (spectrum.label + " · " if len(spectra) > 1 else "") + channel.capitalize()
                ax.plot(
                    x[mask],
                    y[mask],
                    color=color,
                    lw=1.4,
                    ls="-" if channel == "through" else "--",
                    label=label,
                )
        ax.set_xlabel("Wavelength (nm)", labelpad=10)
        ax.set_ylabel(
            "Relative power (dB; each trace normalized to its full-range maximum)"
            if options.scale == "relative_db"
            else "Exported power (normalization unverified)",
            labelpad=10,
            fontsize=9,
        )
        ax.grid(color="#e9eef1", lw=0.7)
        ax.legend(
            loc="upper right",
            fontsize=8,
            frameon=True,
            facecolor="white",
            edgecolor="#edf0f2",
            ncol=2 if len(spectra) > 2 else 1,
        )
        ax.tick_params(labelsize=9, length=0, pad=6)
        ax.margins(x=0.01)
        return _finish(fig, fmt)
