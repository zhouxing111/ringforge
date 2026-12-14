# RingForge

[简体中文](README.md) | **English**

**Microring resonator design, FDTD automation, and optical spectrum analysis.**

`v0.4.1` · Native desktop app · Python 3.11+ · [MIT License](LICENSE)

[Download for Windows](https://github.com/zhouxing111/ringforge/releases/latest) · [Get started](#get-started) · [FDTD setup](src/ringforge/guide/fdtd_queue.md) · [Documentation](#documentation)

![A varying-width elliptical resonator in the white Material-inspired RingForge desktop](docs/images/ringforge-geometry.png)

RingForge brings microring modeling, simulation queues, and spectrum analysis into one desktop application. Change a dimension and inspect the shape and width profile. Once a design is ready, use an established Lumerical project as a template, run a batch, and compare the resulting Through and Drop spectra.

The project grew out of a practical need: comparing resonator shapes, width profiles, and fabrication variations involves a lot of repeated setup. RingForge handles those steps so that each design is easier to revisit and compare. Geometry design and analysis of existing spectra work without a commercial solver.

## What you can do

- **Design resonators.** Build circular, elliptical, and racetrack rings with independent centerline and width settings. Edit radii, straight lengths, waveguide widths, and coupling gaps; preview the layout, cross-section, and width profile; check boundaries, actual gaps, and curvature.
- **Automate FDTD runs.** Use the Lumerical Python API (`lumapi`) with an adapted `.fsp` template to generate geometry, place sources and monitors, and run jobs in sequence. Each job keeps its own project and spectra. You can stop after the current job, inspect failures, and retry them.
- **Compare spectra.** Import simulation or measurement CSV files, overlay Through and Drop traces, detect resonances, and estimate FSR and sampled Q. Switch between linear power and relative dB, then export SVG, PDF, PNG, CSV, or JSON.
- **Explore fabrication variations.** Apply width, silicon-thickness, and etch-depth offsets and inspect the resulting geometry, coupling gap, and slab thickness. Save designs and reload them for later comparison.

FDTD automation currently targets a **local Windows workstation**. The execution interface is implemented; compatibility with real templates and mesh/time convergence are still being validated. Start with one standard ring before moving to a batch. Sampled Q is intended for initial comparisons and is not a convergence-validated loaded Q.

## Six reference designs

The built-in library provides six designs with the same centerline perimeter. Load a design as a starting point, edit it, or export it for a comparison study.

| Centerline | Uniform width | Varying width |
| --- | --- | --- |
| Circular | D01 | D02 |
| Elliptical | D03 | D04 |
| Racetrack | D05 | D06 |

All six have a centerline perimeter of approximately **50.2655 µm**. Uniform designs use a 450 nm width; varying-width designs range from 450 to 750 nm. On the racetrack, widening is limited to the bends, while the straight sections remain 450 nm wide.

The default optical settings are **C-band, 1530–1565 nm, a 1550 nm reference wavelength, and TE0**. These can be changed for your study. Six fabrication offsets, together with the nominal case, give **42 geometry cases**. Exporting them does not launch 42 FDTD simulations. See the [reference-design guide](src/ringforge/guide/benchmarks.md) for dimensions, width functions, and offsets.

## Get started

The desktop uses a white Material-inspired theme with icon navigation, parameter cards, and zoomable plots. See the [desktop design notes](docs/DESIGN.md) for visual roles and theme entry points.

### L25 orthogonal studies

Open the L25 dialog from the simulation queue to set nominal radius, coupling gap, ring width, and etch depth, then choose five offsets for each factor. The defaults are **−5, −3, 0, +3, +5 nm**. Generate **25 cases per design**, or **150 cases** across the six reference shapes.

Preview offsets alongside actual dimensions, then export CSV, JSON, and geometry files or add the whole batch to the queue. The all-zero nominal case is already included in the 25 runs. Levels can be edited per factor, and width offsets can optionally apply to both the ring and buses. See the [L25 guide](src/ringforge/guide/orthogonal.md) for units, ordering, and the array construction.

![L25 factor settings and a 25-case preview](docs/images/ringforge-l25.png)

### Windows: download and run

Download **`RingForge.exe`** from [Releases](https://github.com/zhouxing111/ringforge/releases/latest) and open it. No separate Python installation is needed. The first launch creates a workspace at `Documents/RingForge`.

To run FDTD jobs, install Lumerical FDTD on the same Windows computer, configure a valid license, and prepare an adapted `.fsp` template. The single-file application can also launch its own solver worker, so the queue does not need a separate Python environment.

The desktop interface is currently in Chinese. This page describes installation and the main workflow in English.

### Install from source

Use Python 3.11 or later. macOS and Linux currently run from source. If you plan to use `lumapi`, also check that your Python version is supported by your Ansys installation.

```bash
git clone https://github.com/zhouxing111/ringforge.git
cd ringforge
python -m venv .venv
```

macOS / Linux:

```bash
.venv/bin/python -m pip install -e .
.venv/bin/ringforge desktop --workspace .
```

Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\ringforge-desktop.exe --workspace .
```

## From a design to a set of results

1. **Set up the design.** Choose the geometry, width profile, and wavelength range, then inspect the preview. When FDTD connects, material and BOX information are read from the template.
2. **Add jobs.** Queue the current design or the six reference designs. Jobs keep the parameters they had when added, so later edits do not change them.
3. **Connect and run.** Select the Ansys API directory, template, and object names. After the preflight check, start the queue. RingForge opens and reuses its own visible FDTD session.
4. **Compare and export.** Open the returned spectra in the analysis page, compare resonances and FSR, and export figures or data.

![Six reference designs waiting in the RingForge simulation queue](docs/images/ringforge-queue.png)

*All six jobs shown here are pending. No solver is connected in this screenshot.*

A template needs to be adapted once. RingForge then updates the geometry, sources, monitors, and simulation region for each design, leaving the original template intact and saving results in separate job folders. Object conventions and first-time setup are covered in the [FDTD automation guide](src/ringforge/guide/fdtd_queue.md).

## Python and batch workflows

You can use the same geometry functions in your own Python scripts:

```python
from ringforge.benchmarks import pilot_config
from ringforge.geometry import generate_geometry

project = pilot_config("D06")
geometry = generate_geometry(project.geometry)
# Coordinates in geometry are in meters.
```

Export the six reference designs and their 42 geometry cases:

```bash
ringforge benchmarks --output artifacts/benchmarks
```

Activate the installation environment first, or use the `ringforge` executable inside `.venv`. The [interface guide](src/ringforge/guide/interfaces.md) describes inputs, outputs, and data formats.

## What's next

The immediate focus is validation on real FDTD workstations and standard devices. Next come arbitrary-position width control, general batch-design imports, and broader fabrication-tolerance studies. Performance prediction, inverse design, and GDSII export are also planned.

## Documentation

The detailed guides below are currently in Chinese.

- [Quick start](src/ringforge/guide/quickstart.md)
- [Reference designs and fabrication offsets](src/ringforge/guide/benchmarks.md)
- [L25 orthogonal cases, preview, and queueing](src/ringforge/guide/orthogonal.md)
- [FDTD templates and automated runs](src/ringforge/guide/fdtd_queue.md)
- [Python interfaces, data formats, and exports](src/ringforge/guide/interfaces.md)
- [Batch-design import proposal](docs/GEOMETRY_IMPORT_V2.md)
- [Architecture](src/ringforge/guide/architecture.md) · [Development and validation notes](docs/VALIDATION.md) · [Changelog](CHANGELOG.md)

## Contributing

Questions, bug reports, and ideas are welcome in [Issues](https://github.com/zhouxing111/ringforge/issues), as are pull requests. For a bug report, a version number, steps to reproduce, and a small example you can share are especially helpful.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup and checks.

## License

RingForge is available under the [MIT License](LICENSE). Lumerical and foundry PDKs must be obtained separately; neither is included in this repository.
