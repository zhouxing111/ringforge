"""One isolated lumapi owner; JSON-line commands, serial jobs, no Qt imports."""

import argparse
import contextlib
import hashlib
import importlib
import io
import json
import os
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

import numpy as np

from ringforge import __version__
from ringforge.backends import LumericalGeometryAdapter
from ringforge.config import atomic_write, config_hash
from ringforge.exports import geometry_bundle
from ringforge.jobs import JobStore, StationSettings
from ringforge.models import ProjectConfig

PREFIX = "RINGFORGE_EVENT "


@contextlib.contextmanager
def solver_run_directory(archive: Path, session=None):
    """Run the GPU engine on an ASCII path and preserve logs on success or failure."""
    archive = archive.resolve()
    if str(archive).isascii():
        (archive / "simulation").mkdir(exist_ok=True)
        yield archive
        return
    temp_root = Path(tempfile.gettempdir()).resolve()
    stage = Path(tempfile.mkdtemp(prefix="ringforge-solver-", dir=temp_root)).resolve()
    if not str(stage).isascii():
        raise ValueError("求解器临时目录包含非英文字符，请选择纯英文数据目录后重试")
    (stage / "simulation").mkdir()
    try:
        yield stage
    finally:
        safe_to_cleanup = True
        if session is not None:
            try:
                # A long-lived FDTD session must not retain a removed cwd.
                session.cd(str(temp_root))
            except Exception:
                safe_to_cleanup = False
        # If copying fails, retain the staging directory for recovery.
        shutil.copytree(stage, archive, dirs_exist_ok=True)
        if (
            safe_to_cleanup
            and stage.parent == temp_root
            and stage.name.startswith("ringforge-solver-")
        ):
            shutil.rmtree(stage)


@contextlib.contextmanager
def workstation_lease(state: Path):
    """OS releases the lease after crashes; stale lock files do not imply ownership."""
    state.mkdir(parents=True, exist_ok=True)
    with (state / "solver.lock").open("a+b") as stream:
        stream.seek(0, os.SEEK_END)
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        try:
            if sys.platform == "win32":
                import msvcrt

                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("此工作区已有 FDTD 工作进程，不能同时启动两个队列") from exc
        try:
            yield
        finally:
            stream.seek(0)
            if sys.platform == "win32":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream, fcntl.LOCK_UN)


def file_hash(path: Path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class TemplateRunner:
    def __init__(self, settings: StationSettings, store: JobStore, factory=None):
        settings.check()
        self.settings, self.store = settings, store
        self.session = None
        # Pin template bytes once; the user's original project is never opened for writing.
        cache = store.state / "template_cache"
        cache.mkdir(parents=True, exist_ok=True)
        original = Path(settings.template_fsp)
        digest = file_hash(original)
        self.template = cache / (digest + ".fsp")
        if not self.template.exists():
            temporary = cache / (digest + ".pending")
            shutil.copyfile(original, temporary)
            if file_hash(temporary) != digest:
                temporary.unlink(missing_ok=True)
                raise ValueError("模板在复制过程中发生变化，请保存工程后重新连接")
            os.replace(temporary, self.template)
        if file_hash(self.template) != digest:
            raise ValueError("模板缓存指纹不一致，请检查 template_cache")
        self.template_hash = digest
        if factory is None:
            if sys.platform != "win32":
                raise ValueError("真实 FDTD 队列请在与求解器同机的 Windows 工作站运行")
            directory = str(Path(settings.lumapi_directory).resolve())
            sys.path.insert(0, directory)
            factory = importlib.import_module("lumapi").FDTD
        try:
            self.session = factory(hide=False)
            self.session.load(str(self.template))
            self.session.switchtolayout()
            self.session.groupscope("::model")
            self.check_objects()
            self.template_process = self.read_template_process()
            self.version = str(self.session.version())
            preview = store.state / "preflight" / uuid.uuid4().hex
            preview.mkdir(parents=True)
            self.prepare(
                self.resolve_project(ProjectConfig.model_validate(settings.preview_project)),
                preview,
            )
        except Exception:
            self.close()
            raise

    def close(self):
        if self.session is not None:
            self.session.close()
            self.session = None

    def check_objects(self):
        s = self.settings
        names = [
            s.geometry_group,
            s.solver_name,
            s.source_name,
            s.through_monitor,
            s.drop_monitor,
            s.box_name,
        ]
        if s.cladding_name:
            names.append(s.cladding_name)
        if s.mesh_name:
            names.append(s.mesh_name)
        for name in names:
            if int(self.session.getnamednumber(name)) != 1:
                raise ValueError(f"模板需要唯一对象：{name}；请按接入文档配置名称或路径")

    def read_template_process(self):
        """Read fixed process inputs from the template; users must not edit them."""
        s, api = self.settings, self.session
        reference = s.process_reference or {}
        derived = {}
        try:
            z_min = float(api.getnamed(s.box_name, "z min"))
            derived["box_thickness_nm"] = round(-z_min * 1e9, 6)
        except Exception:
            derived["box_thickness_nm"] = reference.get("box_thickness_nm")
        if not derived["box_thickness_nm"] or derived["box_thickness_nm"] <= 0:
            raise ValueError("无法从模板 BOX 读取厚度；BOX 必须位于 z=−厚度 至 z=0")
        if s.cladding_name:
            derived["upper_cladding"] = str(api.getnamed(s.cladding_name, "material"))
        else:
            derived["upper_cladding"] = str(api.getnamed(s.solver_name, "background material"))
        if not derived["upper_cladding"]:
            raise ValueError("无法从模板读取上包层材料；请检查 cladding 对象或 FDTD 背景材料")
        materials = []
        try:
            api.groupscope("::model::" + s.geometry_group)
            for name in ("Slab", "ring", "BusUpper", "BusLower"):
                try:
                    material = str(api.getnamed(name, "material"))
                except Exception:
                    continue
                if material and material not in materials:
                    materials.append(material)
        except Exception:
            pass
        finally:
            api.groupscope("::model")
        if len(materials) > 1:
            raise ValueError("模板几何组内存在多种芯层材料：" + "、".join(materials))
        derived["core_material"] = materials[0] if materials else reference.get("core_material")
        if not derived["core_material"]:
            raise ValueError(
                "无法从模板几何组读取芯层材料；请保留 Slab / ring / BusUpper / BusLower 对象"
            )
        derived["sidewall_angle_deg"] = 90.0
        return derived

    def resolve_project(self, project: ProjectConfig) -> ProjectConfig:
        """Apply template-owned process values so job configs cannot override them."""
        data = project.input_dict()
        data["process"].update(self.template_process)
        return ProjectConfig.model_validate(data)

    def prepare(self, project: ProjectConfig, folder: Path):
        s, api = self.settings, self.session
        project = self.resolve_project(project)
        reference = s.process_reference or {}
        if project.process.waveguide_type != reference.get("waveguide_type"):
            raise ValueError(
                "任务的 waveguide_type 与连接时确认的模板工艺不同，请更换模板或重新连接"
            )
        bundle = geometry_bundle(project)
        effective = ProjectConfig.model_validate(bundle["effective_config"])
        g, p = bundle["geometry"], effective.process
        if p.sidewall_angle_deg != 90 or not p.core_material:
            raise ValueError("目前仅支持已确认材料名称与 90° 侧壁的挤出几何")
        if effective.geometry.bus_extension_um <= s.port_offset_um + s.pml_buffer_um:
            raise ValueError("总线外延必须大于端口偏移 + PML 缓冲，确保总线伸出仿真区域")
        if file_hash(self.template) != self.template_hash:
            raise ValueError("冻结模板已被修改，停止运行")
        # Always reload the same pinned baseline: changes/results cannot leak across cases.
        api.load(str(self.template))
        api.switchtolayout()
        api.groupscope("::model")
        self.check_objects()
        for axis in ("x", "y", "z"):
            for side in ("min", "max"):
                api.setnamed(s.solver_name, f"{axis} {side} bc", project.simulation.boundary)
        z_min = float(api.getnamed(s.solver_name, "z min"))
        z_max = float(api.getnamed(s.solver_name, "z max"))
        if (
            not np.isfinite([z_min, z_max]).all()
            or not z_min < 0 < p.silicon_thickness_nm * 1e-9 < z_max
        ):
            raise ValueError("模板的垂直仿真范围未覆盖硅层和下包层")
        if s.cladding_name and str(api.getnamed(s.cladding_name, "material")) != p.upper_cladding:
            raise ValueError("模板上包层材料与当前工艺不一致")
        if not np.isclose(
            float(api.getnamed(s.box_name, "z max")), 0, atol=1e-12
        ) or not np.isclose(
            float(api.getnamed(s.box_name, "z min")),
            -p.box_thickness_nm * 1e-9,
            rtol=1e-9,
            atol=1e-12,
        ):
            raise ValueError("模板 BOX 必须位于 z=−BOX厚度 至 z=0；请核对当前工艺")
        if s.cladding_name and (
            float(api.getnamed(s.cladding_name, "z min")) > 0
            or float(api.getnamed(s.cladding_name, "z max")) < z_max
        ):
            raise ValueError("模板上包层需从 z≤0 覆盖至仿真区域顶部")
        api.select(s.geometry_group)
        api.delete()
        api.addstructuregroup()
        api.set("name", s.geometry_group)
        # FDTD can inherit a nonzero insertion position from GUI state.
        # Every generated coordinate is in the model's SI frame.
        for axis in ("x", "y", "z"):
            api.set(axis, 0.0)
        api.groupscope("::model::" + s.geometry_group)
        try:
            LumericalGeometryAdapter().build(api, g, p)
        finally:
            api.groupscope("::model")
        outer = np.asarray(g["outer_boundary"])
        left, right = outer[:, 0].min(), outer[:, 0].max()
        lead = s.port_offset_um * 1e-6
        buffer = s.pml_buffer_um * 1e-6
        lower, upper = g["ports"]["input"][1], g["ports"]["drop"][1]
        bounds = {
            "x min": float(left - lead - buffer),
            "x max": float(right + lead + buffer),
            "y min": float(
                lower - effective.geometry.bus_width_nm * 0.5e-9 - s.transverse_margin_um * 1e-6
            ),
            "y max": float(
                upper + effective.geometry.bus_width_nm * 0.5e-9 + s.transverse_margin_um * 1e-6
            ),
        }
        for key, value in bounds.items():
            api.setnamed(s.solver_name, key, value)
            if s.mesh_name:
                api.setnamed(s.mesh_name, key, value)
            for name in (s.box_name, s.cladding_name):
                if name:
                    api.setnamed(name, key, value + (-1e-6 if key.endswith("min") else 1e-6))
        group = "::model::" + s.geometry_group + "::"
        for index in range(len(g["ring_polygons"]) + len(g["bus_polygons"])):
            api.setnamed(
                group + f"rf_polygon_{index:02d}",
                "override mesh order from material database",
                True,
            )
            api.setnamed(group + f"rf_polygon_{index:02d}", "mesh order", 1)
        if p.slab_thickness_nm > 0:
            for key, value in bounds.items():
                api.setnamed(
                    group + "rf_slab", key, value + (-1e-6 if key.endswith("min") else 1e-6)
                )
            api.setnamed(group + "rf_slab", "override mesh order from material database", True)
            api.setnamed(group + "rf_slab", "mesh order", 1)
        api.setnamed(s.solver_name, "dimension", "3D")
        api.setnamed(s.solver_name, "mesh accuracy", project.simulation.mesh_accuracy)
        api.setnamed(
            s.solver_name, "simulation time", project.simulation.simulation_time_ps * 1e-12
        )
        api.setnamed(s.solver_name, "auto shutoff min", project.simulation.auto_shutoff)
        optical = project.optical
        api.setglobalsource("wavelength start", optical.wavelength_start_nm * 1e-9)
        api.setglobalsource("wavelength stop", optical.wavelength_stop_nm * 1e-9)
        api.setglobalmonitor("use source limits", True)
        api.setglobalmonitor("frequency points", project.simulation.wavelength_points)
        api.setnamed(s.source_name, "override global source settings", False)
        api.setnamed(s.source_name, "injection axis", "x-axis")
        api.setnamed(s.source_name, "direction", "Forward")
        api.setnamed(
            s.source_name,
            "mode selection",
            "fundamental TE mode" if optical.polarization == "TE0" else "fundamental TM mode",
        )
        center_z = (p.slab_thickness_nm + p.etch_depth_nm / 2) * 1e-9
        for name, x, y in (
            (s.source_name, left - lead, lower),
            (s.through_monitor, right + lead, lower),
            (s.drop_monitor, left - lead, upper),
        ):
            if name != s.source_name:
                api.setnamed(name, "monitor type", "2D X-normal")
                api.setnamed(name, "override global monitor settings", False)
            api.setnamed(name, "x", float(x))
            api.setnamed(name, "y", float(y))
            api.setnamed(name, "z", center_z)
        origin = [float(api.getnamed(s.geometry_group, axis)) for axis in ("x", "y", "z")]
        if not np.isfinite(origin).all() or not np.allclose(origin, 0, atol=1e-15, rtol=0):
            raise ValueError(f"生成几何组存在非零偏移（m）：{origin}，停止预检与运行")
        object_audit = {}
        for index in range(len(g["ring_polygons"]) + len(g["bus_polygons"])):
            name = group + f"rf_polygon_{index:02d}"
            actual = [float(api.getnamed(name, key)) for key in ("x", "y", "z min", "z max")]
            expected = [0, 0, p.slab_thickness_nm * 1e-9, p.silicon_thickness_nm * 1e-9]
            if not np.isfinite(actual).all() or not np.allclose(
                actual, expected, atol=1e-15, rtol=1e-9
            ):
                raise ValueError(f"器件对象坐标与统一坐标不一致：{name} {actual}")
            object_audit[name] = dict(zip(("x", "y", "z_min", "z_max"), actual))
        if p.slab_thickness_nm > 0:
            slab_z = [float(api.getnamed(group + "rf_slab", key)) for key in ("z min", "z max")]
            if not np.allclose(slab_z, [0, p.slab_thickness_nm * 1e-9], atol=1e-15, rtol=1e-9):
                raise ValueError("Slab 实际高度与工艺配置不一致")
            object_audit[group + "rf_slab"] = dict(zip(("z_min", "z_max"), slab_z))
        atomic_write(
            folder / "geometry_audit.json",
            json.dumps(
                {
                    "coordinate_unit": "m",
                    "group_origin": origin,
                    "objects": object_audit,
                    "coordinate_readback_passed": True,
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
        atomic_write(
            folder / "geometry.json", json.dumps(bundle, ensure_ascii=False, allow_nan=False)
        )
        atomic_write(folder / "config.json", json.dumps(project.input_dict(), ensure_ascii=False))
        atomic_write(folder / "station.json", s.model_dump_json(indent=2))
        api.save(str(folder / "simulation.fsp"))
        return bundle

    def extract(self, folder: Path):
        s = self.settings
        if hasattr(self.session, "haveresult") and any(
            not self.session.haveresult(name, "T") for name in (s.through_monitor, s.drop_monitor)
        ):
            errors = []
            for log in folder.glob("*.log"):
                errors.extend(
                    line
                    for line in log.read_text("utf-8", errors="replace").splitlines()
                    if "ERROR" in line.upper()
                )
            detail = "\n".join(errors[-5:]) or "请检查 simulation_p0.log 中的求解器错误"
            raise ValueError("求解器未生成 Through/Drop 数据：\n" + detail)
        raw = [self.session.getresult(name, "T") for name in (s.through_monitor, s.drop_monitor)]
        arrays = [
            (np.asarray(x["lambda"], dtype=float).ravel(), np.asarray(x["T"], dtype=float).ravel())
            for x in raw
        ]
        np.savez_compressed(
            folder / "raw_power.npz",
            through_lambda=arrays[0][0],
            through_T=arrays[0][1],
            drop_lambda=arrays[1][0],
            drop_T=arrays[1][1],
        )
        for wave, power in arrays:
            if (
                len(wave) < 6
                or wave.shape != power.shape
                or not np.isfinite(wave).all()
                or not np.isfinite(power).all()
                or np.any(wave <= 0)
                or len(np.unique(wave)) != len(wave)
            ):
                raise ValueError("监视器返回的波长 / 功率无效，原始结果已保留")
        arrays = [(w[np.argsort(w)], t[np.argsort(w)]) for w, t in arrays]
        if arrays[0][0].shape != arrays[1][0].shape or not np.allclose(
            arrays[0][0], arrays[1][0], rtol=1e-10, atol=1e-15
        ):
            raise ValueError("Through 与 Drop 波长网格不一致；不进行隐式插值")
        through, drop = arrays[0][1] * s.through_sign, arrays[1][1] * s.drop_sign
        if np.any(through < 0) or np.any(drop < 0):
            raise ValueError("方向修正后仍有负功率，请核对监视器方向；原始结果已保留")
        stream = io.StringIO()
        np.savetxt(
            stream,
            np.column_stack((arrays[0][0] * 1e9, through, drop)),
            delimiter=",",
            header="wavelength_nm,through_T,drop_forward_T",
            comments="",
        )
        atomic_write(folder / "spectrum.csv", stream.getvalue())
        self.session.save(str(folder / "simulation.fsp"))


def run_batch(store: JobStore, runner: TemplateRunner, identifiers: list[str], emit):
    if len(identifiers) > 1000 or len(set(identifiers)) != len(identifiers):
        raise ValueError("单次最多运行 1000 个不重复的任务")
    emit("batch_started")
    try:
        for identifier in identifiers:
            if store.stop_path.exists():
                break
            row = store.claim(identifier)
            if row is None:
                continue
            folder = store.result_folder(identifier)
            phase = "preparing"
            owns_folder = False
            emit("job", id=identifier, status=phase)
            try:
                if folder.exists():
                    if (
                        not (folder / "requested_config.json").is_file()
                        or (folder / "simulation.fsp").exists()
                    ):
                        raise ValueError("Output directory is not an unused archived case")
                else:
                    folder.mkdir(parents=True, exist_ok=False)
                owns_folder = True
                config = ProjectConfig.model_validate_json(row["config_json"])
                if row["software_version"] != __version__:
                    raise ValueError(
                        "任务创建版本与工作进程不同，请核对后重新入队；不隐式重算旧版本任务"
                    )
                if config_hash(config) != row["config_hash"]:
                    raise ValueError("任务配置指纹不一致")
                requested_hash = config_hash(config)
                config = runner.resolve_project(config)
                atomic_write(folder / "requested_config.json", row["config_json"])
                with solver_run_directory(folder, runner.session) as run_folder:
                    runner.prepare(config, run_folder)
                    shutil.copyfile(runner.template, run_folder / "template.fsp")
                    store.transition(identifier, phase, "running", output_dir=str(folder))
                    phase = "running"
                    emit("job", id=identifier, status=phase)
                    runner.session.cd(str(run_folder))
                    runner.session.run()
                    store.transition(identifier, phase, "exporting")
                    phase = "exporting"
                    emit("job", id=identifier, status=phase)
                    runner.extract(run_folder)
                    atomic_write(
                        run_folder / "receipt.json",
                        json.dumps(
                            {
                                "software_version": __version__,
                                "solver_version": runner.version,
                                "config_hash": config_hash(config),
                                "requested_config_hash": requested_hash,
                                "template_sha256": runner.template_hash,
                                "solver_completed": True,
                                "physical_validation": "unverified",
                                "normalization": "monitor T; source-normalized, not de-embedded",
                                "convergence_validated": False,
                                "experiment": config.experiment.model_dump()
                                if config.experiment
                                else None,
                            },
                            ensure_ascii=False,
                            indent=2,
                        ),
                    )
                store.transition(identifier, phase, "succeeded")
                emit("job", id=identifier, status="succeeded")
            except Exception as exc:
                store.transition(
                    identifier, phase, "failed", error=str(exc), output_dir=str(folder)
                )
                if owns_folder:
                    atomic_write(folder / "error.txt", str(exc))
                emit("job", id=identifier, status="failed", error=str(exc))
                break
    finally:
        emit("batch_finished")


def serve(workspace: Path, incoming, emit, factory=None):
    store = JobStore(workspace)
    runner = None
    with workstation_lease(store.state):
        store.recover()
        emit("ready")
        try:
            for line in incoming:
                try:
                    command = json.loads(line)
                    if command["command"] == "connect":
                        if runner is not None:
                            raise ValueError("已有连接，请先断开")
                        runner = TemplateRunner(store.settings(), store, factory)
                        emit(
                            "connected",
                            version=runner.version,
                            template_sha256=runner.template_hash,
                            process=runner.template_process,
                        )
                    elif command["command"] == "run":
                        if runner is None:
                            raise ValueError("请先连接 FDTD")
                        identifiers = command["job_ids"]
                        if not isinstance(identifiers, list) or any(
                            not isinstance(x, str) for x in identifiers
                        ):
                            raise ValueError("任务 ID 格式不正确")
                        run_batch(store, runner, identifiers, emit)
                    elif command["command"] == "shutdown":
                        break
                    else:
                        raise ValueError("未知工作进程命令")
                except Exception as exc:
                    emit("error", error=str(exc))
        finally:
            if runner is not None:
                runner.close()


def ensure_worker_streams():
    """Windowed packaged builds may start without Python-level standard streams."""
    if sys.stdin is None:
        sys.stdin = os.fdopen(os.dup(0), "r", encoding="utf-8")
    else:
        sys.stdin.reconfigure(encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = os.fdopen(os.dup(1), "w", encoding="utf-8", line_buffering=True)
    else:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    args = parser.parse_args()
    ensure_worker_streams()

    def emit(event, **data):
        print(PREFIX + json.dumps({"event": event, **data}, ensure_ascii=False), flush=True)

    try:
        serve(args.workspace, sys.stdin, emit)
    except Exception as exc:
        emit("fatal", error=str(exc))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
