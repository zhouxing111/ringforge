import hashlib

import numpy as np
import pytest

from ringforge.analysis import AnalysisOptions, analyze_spectrum
from ringforge.datasets import DatasetCatalog, ImportSpec, Spectrum, read_csv
from ringforge.plotting import PlotOptions, render_spectra


def lorentzian_spectrum(points=5001):
    x = np.linspace(1500, 1560, points)
    drop = sum(0.7 / (1 + ((x - center) / 0.15) ** 2) for center in [1510, 1530, 1550])
    return Spectrum(
        "synthetic-test",
        "Analytic Lorentzian test",
        "test",
        "test",
        x,
        {"through": 1 - drop, "drop": drop},
        [],
    )


def test_resonance_algorithm_against_known_linewidth_and_fsr():
    result = analyze_spectrum(lorentzian_spectrum(), AnalysisOptions())
    assert result["resonance_count"] == 3
    assert result["mean_fsr_nm"] == pytest.approx(20, abs=0.02)
    for row in result["resonances"]:
        assert row["fwhm_nm"] == pytest.approx(0.3, rel=0.01)
        assert row["resolved"]
    assert result["loaded_q_validated"] is None


def test_underresolved_q_is_not_promoted_to_validated_q():
    result = analyze_spectrum(lorentzian_spectrum(301))
    assert any(not row["resolved"] for row in result["resonances"])
    assert result["loaded_q_validated"] is None
    assert any("不足 5" in flag for flag in result["quality_flags"])


def test_flat_signal_no_resonances():
    spectrum = lorentzian_spectrum()
    spectrum.channels = {"through": np.ones(len(spectrum.wavelength_nm))}
    result = analyze_spectrum(spectrum)
    assert result["resonance_count"] == 0
    assert result["mean_fsr_nm"] is None


def test_csv_descending_metre_axis_and_explicit_drop_sign():
    text = "lambda,T,D\n" + "".join(f"{(1510 - i) * 1e-9},0.8,-0.2\n" for i in range(6))
    spectrum = read_csv(
        ImportSpec(
            filename="ring.csv",
            text=text,
            wavelength_column="lambda",
            through_column="T",
            drop_column="D",
            wavelength_unit="m",
            drop_sign=-1,
        ),
        "one",
        "test.csv",
    )
    assert spectrum.wavelength_nm[0] == pytest.approx(1505)
    np.testing.assert_allclose(spectrum.channels["drop"], 0.2)
    assert spectrum.sha256 == hashlib.sha256(text.encode()).hexdigest()


@pytest.mark.parametrize(
    "rows",
    [
        ["1500,0.8,0.2"] * 6,
        [f"{1500 + i},nan,0.2" for i in range(6)],
        [f"{1500 + i},0.8,-0.2" for i in range(6)],
        [f"{1500 + i},0.8," for i in range(6)],
    ],
)
def test_bad_csv_rejected_without_silent_repairs(rows):
    with pytest.raises(ValueError):
        read_csv(
            ImportSpec(filename="bad.csv", text="wavelength_nm,through,drop\n" + "\n".join(rows)),
            "bad",
            "test",
        )


def test_db_conversion_is_power_not_amplitude():
    text = "wavelength_nm,through\n" + "".join(f"{1500 + i},-10\n" for i in range(6))
    spectrum = read_csv(
        ImportSpec(filename="db.csv", text=text, drop_column=None, power_unit="dB"), "db", "test"
    )
    np.testing.assert_allclose(spectrum.channels["through"], 0.1)


def test_discovery_and_import_preserve_exact_source_bytes(tmp_path):
    path = tmp_path / "legacy.csv"
    content = "wavelength_nm,through,drop\r\n" + "".join(
        f"{1500 + i},0.8,0.2\r\n" for i in range(6)
    )
    path.write_bytes(b"\xef\xbb\xbf" + content.encode())
    original = path.read_bytes()
    catalog = DatasetCatalog(tmp_path)
    assert len(catalog.datasets) == 1
    assert next(iter(catalog.datasets.values())).sha256 == hashlib.sha256(original).hexdigest()
    added = catalog.import_csv(ImportSpec(filename="new.csv", text=content))
    catalog.refresh()
    assert len(catalog.datasets) == 2
    assert catalog.get(added.id).sha256 == added.sha256
    assert path.read_bytes() == original


def test_symlink_file_is_not_discovered(tmp_path):
    outside = tmp_path.parent / "external.csv"
    outside.write_text("wavelength_nm,through\n1500,1\n", encoding="utf-8")
    try:
        (tmp_path / "link.csv").symlink_to(outside)
    except OSError:
        pytest.skip("symlink creation not available")
    assert not DatasetCatalog(tmp_path).datasets


def test_plot_window_and_zero_power_rejected():
    with pytest.raises(ValueError):
        PlotOptions(wavelength_min_nm=1560, wavelength_max_nm=1500)
    with pytest.raises(ValueError):
        render_spectra([lorentzian_spectrum()], PlotOptions(wavelength_min_nm=1600))
    spectrum = lorentzian_spectrum()
    spectrum.channels = {"drop": np.zeros_like(spectrum.wavelength_nm)}
    with pytest.raises(ValueError):
        render_spectra([spectrum], PlotOptions(scale="relative_db"))
