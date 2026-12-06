"""Sampled resonance estimates with explicit resolution and normalization limits."""

import warnings

import numpy as np
from pydantic import Field
from scipy.signal import find_peaks, peak_widths

from ringforge import __version__
from ringforge.datasets import Spectrum
from ringforge.models import Model


class AnalysisOptions(Model):
    prominence_fraction: float = Field(default=0.18, gt=0, le=1)
    min_separation_nm: float = Field(default=6, gt=0, le=1000)


def analyze_spectrum(spectrum: Spectrum, options: AnalysisOptions | None = None) -> dict:
    options = options or AnalysisOptions()
    x = spectrum.wavelength_nm
    channel = "drop" if "drop" in spectrum.channels else "through"
    y = spectrum.channels[channel]
    z = y if channel == "drop" else -y
    spread = float(np.ptp(z))
    indices, _ = find_peaks(z, prominence=max(spread * options.prominence_fraction, 1e-30))
    # Nonmaximum suppression in wavelength coordinates, valid for nonuniform grids.
    selected = []
    for index in sorted(indices, key=lambda i: z[i], reverse=True):
        if all(abs(x[index] - x[other]) >= options.min_separation_nm for other in selected):
            selected.append(int(index))
    selected.sort()
    rows = []
    if selected:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            _, _, lefts, rights = peak_widths(z, selected, rel_height=0.5)
        for index, left, right in zip(selected, lefts, rights):
            lo = float(np.interp(left, np.arange(len(x)), x))
            hi = float(np.interp(right, np.arange(len(x)), x))
            fwhm = hi - lo
            resolved = right - left >= 5
            edge = left < 1 or right > len(x) - 2
            rows.append(
                {
                    "wavelength_nm": float(x[index]),
                    "sample_index": index,
                    "fwhm_nm": fwhm if fwhm > 0 else None,
                    "sampled_q": float(x[index] / fwhm) if fwhm > 0 else None,
                    "resolved": bool(resolved and not edge),
                    "quality": "sampled_estimate" if resolved and not edge else "under_resolved",
                    "samples_per_linewidth": float(right - left),
                }
            )
    fsr = np.diff([row["wavelength_nm"] for row in rows])
    flags = list(spectrum.notes)
    if any(not row["resolved"] for row in rows):
        flags.append("部分谱线半高宽不足 5 个采样间隔，Q 仅作采样估计，不纳入可信 Q。")
    if any(np.max(values) > 1.02 for values in spectrum.channels.values()):
        flags.append("存在功率值大于 1.02 的样本，需要检查功率归一化与收敛。")
    if max(float(np.max(values)) for values in spectrum.channels.values()) < 1e-3:
        flags.append("导出功率量级小于 10⁻³；未确认参考功率，不提取绝对 ER / IL。")
    if len(rows) < 2:
        flags.append("检测到的谐振不足两个，无法计算 FSR；可调整峰显著度与最小间隔。")
    if "through" in spectrum.channels and "drop" in spectrum.channels and selected:
        dips, _ = find_peaks(-spectrum.channels["through"])
        if len(dips) and len(fsr):
            offsets = [float(min(abs(x[dips] - x[i]))) for i in selected]
            if np.median(offsets) > np.median(fsr) * 0.2:
                flags.append("Through 谷与 Drop 峰存在明显错位；请检查模式、端口和参考归一化。")
    resolved_q = [row["sampled_q"] for row in rows if row["resolved"]]
    return {
        "schema_version": "1.0",
        "software_version": __version__,
        "dataset": spectrum.summary(),
        "options": options.model_dump(),
        "method": "sampled half-prominence; no Lorentzian fit or convergence validation",
        "resonance_channel": channel,
        "resonances": rows,
        "resonance_count": len(rows),
        "mean_fsr_nm": float(np.mean(fsr)) if len(fsr) else None,
        "median_resolved_sampled_q": float(np.median(resolved_q)) if resolved_q else None,
        "loaded_q_validated": None,
        "absolute_er_db": None,
        "absolute_il_db": None,
        "sample_step_median_nm": float(np.median(np.diff(x))),
        "quality_flags": flags,
    }
