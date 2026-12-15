# RingForge

[简体中文](README.md) | **English**

**Microring resonator design, FDTD automation, and optical spectrum analysis.**

RingForge brings parametric microring modeling, study generation, simulation queues, and result analysis into one desktop application. Start with a design, compare shapes and width profiles, then use an established Lumerical project to run a batch and compare its Through and Drop spectra.

`v0.6.0` · Native desktop app · Python 3.11+ · [MIT License](LICENSE)

[Download for Windows](https://github.com/zhouxing111/ringforge/releases/latest) · [Installation](#installation) · [Workflow](#workflow) · [Documentation](#documentation)

![Parameters and geometry preview for a varying-width elliptical resonator](docs/images/ringforge-geometry.png)

## Features

- **Process and optical settings.** Edit silicon thickness, etch depth, wavelength range, and simulation parameters. Slab thickness is calculated automatically; material and BOX information are read from the FDTD template when connected.
- **Parametric geometry.** Build circular, elliptical, and racetrack rings with uniform or segment-based width profiles. Inspect layouts, cross-sections, and width curves, with checks for boundaries, gaps, and curvature.
- **Varying-width LHS designs.** Keep upper and lower coupling-width plateaus fixed, sample bend maximum widths and transition exponents, and generate 1–128 nominal models. Preview each geometry and width curve before archiving and queueing the batch.
- **Model and tolerance sweeps.** Define nominal parameter ranges and steps, then expand Cartesian or L25 tolerance cases within each model, with live task counts.
- **Tolerance studies.** Generate L25 orthogonal cases for radius, coupling gap, ring width, and etch depth. Preview actual dimensions, export the cases, or add a batch to the queue.
- **Automated FDTD queues.** Use an adapted `.fsp` template to generate geometry, position sources and monitors, run jobs in sequence, and save separate projects and spectra. Stop after the current job, inspect failures, and retry them.
- **Spectrum comparison and export.** Import simulation or measurement CSV files, compare Through and Drop traces, detect resonances, estimate FSR and sampled Q, and export figures and analysis records.
- **Design and result records.** Save configurations and design snapshots. Jobs retain their parameters, case identifiers, template hashes, and software versions so that results can be traced back to their inputs.

Geometry design and analysis of existing spectra work independently. Automated simulation requires Lumerical FDTD on the same workstation, a valid license, and an adapted reference project.

## Installation

### Windows

Download **`RingForge.exe`** from [Releases](https://github.com/zhouxing111/ringforge/releases/latest) and open it. No separate Python installation is needed. The first launch creates a workspace at `Documents/RingForge`.

For FDTD runs, use RingForge on the Windows workstation where Lumerical FDTD is installed. The single-file application launches its own solver worker; configure the template using the workflow below.

The desktop interface is currently in Chinese. This README covers installation and the main workflow in English.

### From source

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

## Workflow

### 1. Set up the process and geometry

In the process and simulation page, configure the cross-section, optical settings, and simulation parameters. The initial cross-section uses **220 nm silicon, a 130 nm etch, and a 90 nm slab**. Slab thickness is calculated as silicon thickness minus etch depth. The default scan is **C-band, 1530–1565 nm**, with a **1550 nm** reference wavelength and **TE0** as the target mode.

In the geometry page, choose the centerline shape and width profile, then enter dimensions such as radius, gap, and bus width. The library includes six designs with the same centerline perimeter:

| Centerline | Uniform width | Varying width |
| --- | --- | --- |
| Circular | D01 | D02 |
| Elliptical | D03 | D04 |
| Racetrack | D05 | D06 |

All six have a centerline perimeter of approximately **50.2655 µm**. Uniform designs use a 450 nm width; varying-width designs range from 450 to 750 nm. On the racetrack, widening is limited to the bends, while the straight sections remain 450 nm wide. Load a reference, change its parameters, and save it as your own design. Dimensions and width functions are described in the [reference-design guide](src/ringforge/guide/benchmarks.md).

### 2. Generate the cases to compare

For circular or elliptical varying-width designs, open **Project → 非均匀线宽 LHS**. Set the fixed coupling width, plateau length, maximum-width and transition-exponent ranges, sample count, and seed. Generate and inspect each geometry and width curve before queueing. A configurable continuous width-slope limit and geometry checks apply to the whole batch; invalid samples are not silently discarded. See the [LHS guide](src/ringforge/guide/width_lhs.md) (Chinese).

![Fixed coupling-width plateaus and a 32-model LHS preview](docs/images/ringforge-width-lhs.png)

For regular parameter grids and model-specific error cases, use the model and tolerance sweep dialog. See the [sweep and archive guide](src/ringforge/guide/sweeps.md) (Chinese).

For a comparison of nominal designs, queue the current design or the six references directly. To study offsets in the four parameters, open the L25 dialog from the simulation queue or the Project menu (Ctrl+L):

1. Set nominal radius, coupling gap, ring width, and etch depth.
2. Set five offsets per factor. The defaults are **−5, −3, 0, +3, +5 nm**.
3. Generate a preview, check offsets and actual dimensions, then export the cases or queue the batch.

Each design produces **25 cases**, or **150 cases** across the six references. The all-zero nominal case is already included in each set of 25. Nominal radius uses µm; all offsets use nm and are converted by the software. Offset levels can be edited separately for each factor. Width offsets apply to the ring by default, with an option to change the ring and buses together.

![L25 factor settings and a 25-case preview](docs/images/ringforge-l25.png)

Exports include a CSV case table, JSON configurations, and geometry files with coordinates in meters. Queued jobs keep their parameters as they were when added; later edits do not change them. Generating or exporting cases does not start the solver: connect FDTD and start the queue when ready. See the [L25 guide](src/ringforge/guide/orthogonal.md) for ordering, random seeds, and the array definition.

### 3. Connect the template and run FDTD

For the first setup, make a dedicated copy of an `.fsp` project that already runs manually. Follow the setup guide to organize the replaceable geometry group, FDTD region, mode source, and Through/Drop power monitors.

In the simulation queue, select the Ansys API directory, reference project, and object names. Confirm the template settings and connect FDTD. RingForge opens and manages its own visible FDTD session, reads material and BOX information, and generates a preflight project. Once connected, start the queue.

For each job, RingForge generates geometry, updates sources and monitors, sets the scan, runs the simulation, and saves a separate project and spectrum. The original template stays intact. Outputs are organized as `data/BATCH/MODEL/CASE/`, with a configurable data root; existing `results/JOB_ID/` archives remain readable. After the template has been adapted, individual jobs do not require manually opening a project or clicking Run.

Use Shift or Ctrl to select queue rows, Delete to remove them, or clear the queue. Archived configurations and results are retained, and active jobs are protected.

![Six reference designs waiting in the RingForge simulation queue](docs/images/ringforge-queue.png)

*All six jobs shown here are pending. No solver is connected in this screenshot.*

To pause scheduling, choose the option to stop after the current job. That job finishes exporting, and the remaining jobs stay pending. Object conventions, automated updates, and failure recovery are covered in the [FDTD automation guide](src/ringforge/guide/fdtd_queue.md).

### 4. Compare spectra and export results

Select returned simulation spectra in the analysis page, or import an existing CSV. For nonstandard files, specify the wavelength and Through/Drop columns, units, and power direction.

All datasets use the same plotting and analysis functions. Overlay traces, switch between linear power and relative dB, set the display wavelength range, and inspect resonances, FSR, and sampled Q. Export figures as **SVG, PNG, or PDF** and analysis records as **CSV or JSON**. Source references and hashes remain with the records so you can find the corresponding data and design.

## Python interfaces and batch exports

Scripts and the desktop application share the same geometry modules. This example loads the D06 reference and generates the common geometry output:

```python
from ringforge.benchmarks import pilot_config
from ringforge.geometry import generate_geometry

project = pilot_config("D06")
geometry = generate_geometry(project.geometry)
# Coordinates in geometry are in meters.
```

Export references or orthogonal cases from the command line:

```bash
# Six references, each with a nominal case and six fabrication offsets: 42 geometry cases
ringforge benchmarks --output artifacts/benchmarks

# Generate 25 L25 cases from a project configuration
ringforge orthogonal --config project.yaml --output artifacts/l25

# Generate an L25 set for each of the six references: 150 cases
ringforge orthogonal --config project.yaml --pilot --output artifacts/six_shapes_l25
```

These commands generate configurations and geometry files only. Activate the installation environment first, or use the `ringforge` executable inside `.venv`. The [interface guide](src/ringforge/guide/interfaces.md) covers configuration formats, geometry inputs and outputs, and custom module integration.

## Current scope and planned work

FDTD automation currently targets a **local Windows workstation**. Template compatibility, mode selection, and mesh/time convergence need to be validated on that workstation. Start with one standard ring before moving to a batch. Sampled Q is an estimate and does not replace a convergence-validated loaded Q.

Geometry currently supports uniform and fixed segment-based width profiles. Arbitrary-position width control and general batch-design imports are planned; the [batch-import format proposal](docs/GEOMETRY_IMPORT_V2.md) is a draft. Further work includes broader fabrication-tolerance analysis, performance prediction, inverse design, and GDSII export.

## Documentation

The detailed guides below are currently in Chinese.

- [Quick start](src/ringforge/guide/quickstart.md)
- [Reference designs and fabrication offsets](src/ringforge/guide/benchmarks.md)
- [L25 orthogonal cases, preview, and queueing](src/ringforge/guide/orthogonal.md)
- [FDTD templates and automated runs](src/ringforge/guide/fdtd_queue.md)
- [Python interfaces, data formats, and exports](src/ringforge/guide/interfaces.md)
- [Architecture](src/ringforge/guide/architecture.md) · [Validation notes](docs/VALIDATION.md) · [Changelog](CHANGELOG.md)

## Contributing

Questions, bug reports, and ideas are welcome in [Issues](https://github.com/zhouxing111/ringforge/issues), as are pull requests. For a bug report, a version number, steps to reproduce, and a small example you can share are especially helpful.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the development setup and checks.

## License

RingForge is available under the [MIT License](LICENSE). Lumerical and foundry PDKs must be obtained separately; neither is included in this repository.
