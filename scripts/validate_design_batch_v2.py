"""Validate the draft batch contract; never import into the app or run a solver."""

import argparse
import csv
import hashlib
import io
import json
import math
import re
from copy import deepcopy
from pathlib import Path, PurePosixPath

from jsonschema import Draft202012Validator
from scipy.special import ellipe

from ringforge.config import atomic_write
from ringforge.models import OpticalConfig, ProcessConfig, SimulationConfig

SCHEMA = Path(__file__).resolve().parents[1] / "docs/schemas/geometry-import-v2.schema.json"
VERSION = "2.0-draft.1"
ID = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")
SHAPES = {
    "circle": ("radius_um",),
    "ellipse": ("a_um", "b_um"),
    "racetrack": ("bend_radius_um", "straight_length_um"),
}
GEOMETRY_FIELDS = set().union(*SHAPES.values())
DESIGN_FIELDS = GEOMETRY_FIELDS | {
    "design_id",
    "centerline_type",
    "ring_width_nm",
    "width_profile_id",
    "topology",
    "upper_bus_width_nm",
    "upper_gap_at_anchor_nm",
    "lower_bus_width_nm",
    "lower_gap_at_anchor_nm",
    "bus_extension_um",
    "process_profile_id",
    "simulation_profile_id",
    "label",
    "tags",
    "notes",
}
CORNER_FIELDS = {"corner_id", "cd_bias_nm", "etch_bias_nm", "silicon_bias_nm", "extra_gap_bias_nm"}


class ProtocolError(ValueError):
    pass


def fail(message):
    raise ProtocolError(message)


def number(value, field):
    try:
        result = float(value)
    except (TypeError, ValueError):
        fail(f"{field}: 需要不含单位的数值")
    if not math.isfinite(result):
        fail(f"{field}: 不允许 NaN / Inf")
    return result


def identifier(value, field):
    if not ID.fullmatch(value):
        fail(f"{field}: ID 必须以字母开头，只包含字母、数字、下划线、点或横线，最长 64 字符")


def strict_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail(f"JSON 出现重复键：{key}")
        result[key] = value
    return result


class BundleReader:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.sources = {}
        self.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(self.schema)

    def read(self, name):
        if not isinstance(name, str) or not name or "\\" in name or ":" in name:
            fail(f"必须使用包内 POSIX 相对路径：{name!r}")
        if PurePosixPath(name).is_absolute() or any(p in ("", ".", "..") for p in name.split("/")):
            fail(f"路径不能越出输入包或包含空片段：{name}")
        target = self.root
        for part in name.split("/"):
            target /= part
            if target.is_symlink():
                fail(f"输入包引用不接受符号链接：{name}")
        if not target.resolve().is_relative_to(self.root) or not target.is_file():
            fail(f"引用的文件不存在或不在输入包内：{name}")
        if target.stat().st_size > 10_000_000:
            fail(f"草案校验器单文件上限为 10 MB：{name}")
        raw = target.read_bytes()
        self.sources[name] = hashlib.sha256(raw).hexdigest()
        return raw.decode("utf-8-sig")

    def check(self, data, definition, source):
        schema = {"$ref": "#/$defs/" + definition, "$defs": self.schema["$defs"]}
        errors = list(Draft202012Validator(schema).iter_errors(data))
        if errors:
            error = errors[0]
            field = ".".join(map(str, error.absolute_path))
            fail(f"{source} {field}: {error.message}")

    def json(self, name, definition):
        try:
            data = json.loads(
                self.read(name),
                object_pairs_hook=strict_pairs,
                parse_constant=lambda value: fail(f"非法 JSON 数值：{value}"),
            )
        except (json.JSONDecodeError, UnicodeError) as exc:
            fail(f"{name}: {exc}")
        self.check(data, definition, name)
        return data

    def csv(self, name, allowed, required):
        reader = csv.DictReader(io.StringIO(self.read(name)))
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)):
            fail(f"{name}: 重复列名")
        unknown, missing = set(fields) - allowed, required - set(fields)
        if unknown or missing:
            fail(f"{name}: 未知列 {sorted(unknown)}；缺少列 {sorted(missing)}")
        records = []
        previous_line = reader.line_num
        for row in reader:
            line = previous_line + 1
            previous_line = reader.line_num
            if None in row or any(value is None for value in row.values()):
                fail(f"{name}:{line}: 单元格数量与表头不一致")
            records.append((line, {key: value.strip() for key, value in row.items()}))
            if len(records) > 10000:
                fail(f"{name}: 草案校验器最多读取 10000 行")
        if not records:
            fail(f"{name}: 没有数据行")
        return records


def width_basics(profile):
    mode = profile["mode"]
    if mode == "control_points":
        values = [point["u"] for point in profile["points"]]
        if values[0] != 0 or any(a >= b for a, b in zip(values, values[1:])):
            fail("线宽控制点须从 u=0 开始并严格递增，不得重复或包含 u=1")
    elif mode == "segments":
        names = [segment["name"] for segment in profile["segments"]]
        if len(set(names)) != len(names):
            fail("线宽区间名称重复")
        for segment in profile["segments"]:
            span = segment["span"]
            if span["coordinate"] == "segment":
                if span["start_t"] >= span["stop_t"]:
                    fail("具名段的 start_t 必须小于 stop_t")
            else:
                start, stop = span["start_u"], span["stop_u"]
                if start == stop or span["wrap"] != (start > stop):
                    fail("全局线宽区间首尾或 wrap 标记不一致")
            if segment["width_nm"] != profile["base_width_nm"] and (
                segment["transition_in_um"] <= 0 or segment["transition_out_um"] <= 0
            ):
                fail("非等宽区间必须有正的进入与离开过渡长度")


def perimeter(centerline):
    shape = centerline["type"]
    if shape == "circle":
        return 2 * math.pi * centerline["radius_um"]
    if shape == "racetrack":
        return 2 * math.pi * centerline["bend_radius_um"] + 2 * centerline["straight_length_um"]
    a, b = centerline["a_um"], centerline["b_um"]
    return float(4 * a * ellipe(1 - (b / a) ** 2))


def width_context(profile, centerline):
    """Scalar span checks only; does not generate or certify any boundary."""
    width_basics(profile)
    if profile["mode"] != "segments":
        return
    length = perimeter(centerline)
    intervals = []
    for segment in profile["segments"]:
        span = segment["span"]
        if span["coordinate"] == "segment":
            if centerline["type"] != "racetrack":
                fail("具名弯道 / 直段配方只能用于 racetrack")
            straight = centerline["straight_length_um"]
            arc = math.pi * centerline["bend_radius_um"]
            starts = {
                "top_straight": length - straight / 2,
                "left_bend": straight / 2,
                "bottom_straight": straight / 2 + arc,
                "right_bend": straight * 1.5 + arc,
            }
            segment_length = straight if "straight" in span["segment"] else arc
            if segment_length == 0:
                fail("零长度跑道直段不能绑定线宽区间")
            start = (starts[span["segment"]] + span["start_t"] * segment_length) % length
            extent = (span["stop_t"] - span["start_t"]) * segment_length
        else:
            start = span["start_u"] * length
            extent = (span["stop_u"] - span["start_u"] + int(span["wrap"])) * length
        if segment["transition_in_um"] + segment["transition_out_um"] > extent + 1e-10:
            fail(f"{segment['name']}: 两侧过渡长度之和超过区间弧长")
        stop = start + extent
        parts = [(start, min(stop, length))]
        if stop > length:
            parts.append((0, stop - length))
        for a, b in parts:
            if any(max(a, c) < min(b, d) - 1e-10 for c, d in intervals):
                fail("线宽区间（含过渡范围）重叠")
        intervals.extend(parts)


def width_range(profile):
    if profile["mode"] == "uniform":
        widths = [profile["width_nm"]]
    elif profile["mode"] == "control_points":
        widths = [p["width_nm"] for p in profile["points"]]
    else:
        widths = [profile["base_width_nm"], *[p["width_nm"] for p in profile["segments"]]]
    return [min(widths), max(widths)]


def compile_row(reader, row, manifest, profiles):
    design_id, shape = row["design_id"], row["centerline_type"]
    identifier(design_id, "design_id")
    if shape not in SHAPES:
        fail(f"未知中心线类型：{shape}")
    unused = GEOMETRY_FIELDS - set(SHAPES[shape])
    if any(row.get(key) for key in unused):
        fail("无关形状的参数列必须留空，不能填 0")
    centerline = {"type": shape, **{key: number(row.get(key), key) for key in SHAPES[shape]}}
    if shape == "ellipse" and centerline["a_um"] < centerline["b_um"]:
        fail("椭圆必须满足 a_um ≥ b_um；方向由 pose 定义")
    if shape == "racetrack":
        centerline["bend_type"] = "circular"
    width_id, uniform = row.get("width_profile_id", ""), row.get("ring_width_nm", "")
    if bool(width_id) == bool(uniform):
        fail("ring_width_nm 与 width_profile_id 必须且只能填写一个")
    if width_id:
        if width_id not in profiles["width"]:
            fail(f"找不到线宽配方：{width_id}")
        width = profiles["width"][width_id]["profile"]
    else:
        width = {"mode": "uniform", "width_nm": number(uniform, "ring_width_nm")}
    process_id = row.get("process_profile_id") or manifest["defaults"]["process_profile_id"]
    simulation_id = (
        row.get("simulation_profile_id") or manifest["defaults"]["simulation_profile_id"]
    )
    if process_id not in profiles["process"] or simulation_id not in profiles["simulation"]:
        fail("工艺或仿真配方 ID 不存在")
    process = profiles["process"][process_id]
    simulation = profiles["simulation"][simulation_id]
    topology = row.get("topology") or "add_drop"
    sides = ["lower", "upper"] if topology == "add_drop" else ["lower"]
    if topology == "all_pass" and any(
        row.get(key) for key in ("upper_bus_width_nm", "upper_gap_at_anchor_nm")
    ):
        fail("all_pass 不得填写上总线参数")
    buses = {
        side: {
            "width_nm": number(row.get(f"{side}_bus_width_nm"), f"{side}_bus_width_nm"),
            "gap_at_anchor_nm": number(
                row.get(f"{side}_gap_at_anchor_nm"), f"{side}_gap_at_anchor_nm"
            ),
            "extension_um": number(row.get("bus_extension_um"), "bus_extension_um"),
        }
        for side in sides
    }
    design = {
        "schema_version": VERSION,
        "kind": "ringforge.design",
        "design_id": design_id,
        "metadata": {
            "label": row.get("label", ""),
            "notes": row.get("notes", ""),
            "tags": [tag.strip() for tag in row.get("tags", "").split(";") if tag.strip()],
        },
        "geometry": {
            "topology": topology,
            "centerline": centerline,
            "width_profile": deepcopy(width),
            "buses": buses,
            "pose": {"origin_um": [0, 0], "rotation_deg": 0},
            "sampling": deepcopy(manifest["defaults"]["geometry_sampling"]),
        },
        "process": deepcopy(process["process"]),
        "optical": deepcopy(process["optical"]),
        "simulation": deepcopy(simulation["simulation"]),
        "simulation_purpose": simulation["purpose"],
    }
    reader.check(design, "design", design_id)
    width_context(width, centerline)
    return design


def validate_bundle(folder: Path):
    reader = BundleReader(folder)
    manifest = reader.json("manifest.json", "manifest")
    profiles = {}
    for kind in ("process", "simulation", "width"):
        profiles[kind] = {}
        for profile_id, name in manifest["profiles"][kind].items():
            data = reader.json(name, kind + "_file")
            if data["profile_id"] != profile_id:
                fail(f"{name}: profile_id 与 manifest 不一致")
            if kind == "process":
                ProcessConfig.model_validate(data["process"])
                OpticalConfig.model_validate(data["optical"])
            elif kind == "simulation":
                SimulationConfig.model_validate(data["simulation"])
            else:
                width_basics(data["profile"])
            profiles[kind][profile_id] = data
    for kind in ("process", "simulation"):
        if manifest["defaults"][kind + "_profile_id"] not in profiles[kind]:
            fail(f"manifest 的默认 {kind} 配方不存在")
    source = manifest["files"]["designs"]
    rows = reader.csv(source, DESIGN_FIELDS, {"design_id", "centerline_type"})
    designs, seen = [], set()
    for line, row in rows:
        try:
            if row["design_id"] in seen:
                fail("同一输入批次出现重复 design_id")
            design = compile_row(reader, row, manifest, profiles)
            seen.add(row["design_id"])
            designs.append(design)
        except ValueError as exc:
            fail(f"{source}:{line} / {row.get('design_id', '')}: {exc}")
    corner_file = manifest["files"]["variations"]
    corners, seen = [], set()
    for line, row in reader.csv(corner_file, CORNER_FIELDS, CORNER_FIELDS):
        key = row["corner_id"]
        identifier(key, f"{corner_file}:{line}")
        if key in seen:
            fail(f"{corner_file}:{line}: 重复 corner_id")
        corners.append(
            {
                "corner_id": key,
                **{
                    field: number(row[field], field)
                    for field in sorted(CORNER_FIELDS - {"corner_id"})
                },
            }
        )
        seen.add(key)
    if (
        sum(all(value == 0 for key, value in row.items() if key != "corner_id") for row in corners)
        != 1
    ):
        fail("必须有且仅有一个全零 nominal 工况")
    for design in designs:
        for corner in corners:
            try:
                process = deepcopy(design["process"])
                process["silicon_thickness_nm"] += corner["silicon_bias_nm"]
                process["etch_depth_nm"] += corner["etch_bias_nm"]
                ProcessConfig.model_validate(process)
                if width_range(design["geometry"]["width_profile"])[0] + corner["cd_bias_nm"] <= 0:
                    fail("扰动后线宽非正")
                for bus in design["geometry"]["buses"].values():
                    if bus["width_nm"] + corner["cd_bias_nm"] <= 0 or (
                        bus["gap_at_anchor_nm"] - corner["cd_bias_nm"] + corner["extra_gap_bias_nm"]
                        <= 0
                    ):
                        fail("扰动后总线宽度或参考间隙非正")
            except ValueError as exc:
                fail(f"{design['design_id']} / {corner['corner_id']}: {exc}")
    report = {
        "protocol_version": VERSION,
        "contract_status": "valid",
        "batch_id": manifest["batch_id"],
        "design_count": len(designs),
        "corner_count": len(corners),
        "expanded_case_count": len(designs) * len(corners),
        "geometry_status": "not_evaluated",
        "database_committed": False,
        "simulation_submitted": False,
        "solver_ready": False,
        "solver_blockers": ["draft_v2_geometry_engine_not_implemented"],
        "unconfirmed_process_fields": {
            key: [
                field
                for field in (
                    "core_material",
                    "box_thickness_nm",
                    "upper_cladding",
                    "sidewall_angle_deg",
                )
                if value["process"][field] in (None, "")
            ]
            for key, value in profiles["process"].items()
        },
        "source_sha256": reader.sources,
        "designs": [
            {
                "design_id": d["design_id"],
                "centerline_type": d["geometry"]["centerline"]["type"],
                "width_mode": d["geometry"]["width_profile"]["mode"],
                "requested_width_range_nm": width_range(d["geometry"]["width_profile"]),
            }
            for d in designs
        ],
    }
    return report, designs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--report", type=Path, help="可选：保存格式预检报告")
    args = parser.parse_args()
    try:
        report, _ = validate_bundle(args.folder)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"草案协议检查失败：{exc}\n")
    output = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)
    if args.report:
        atomic_write(args.report, output + "\n")
    print(output)


if __name__ == "__main__":
    main()
