"""Build geometry only in a licensed Windows Lumerical session; never calls run()."""

import argparse
import importlib
import json
import os
import sys
from pathlib import Path

import numpy as np

from ringforge.backends import LumericalGeometryAdapter
from ringforge.config import config_hash
from ringforge.geometry import apply_process_bias, generate_geometry
from ringforge.models import ProjectConfig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="工作台导出的完整坐标 JSON")
    parser.add_argument("--output", type=Path, required=True, help="新的 .fsp 文件；不覆盖已有文件")
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    if args.output.exists() or args.output.suffix.lower() != ".fsp":
        parser.error("输出必须是尚不存在的 .fsp 文件")
    bundle = json.loads(args.input.read_text(encoding="utf-8"))
    config = ProjectConfig.model_validate(bundle["config"])
    if config_hash(config) != bundle["config_hash"]:
        parser.error("配置指纹不一致，文件可能被修改")
    effective = apply_process_bias(config)
    geometry = generate_geometry(effective.geometry)
    exported = bundle.get("geometry", {})
    same_coordinates = exported.get("coordinate_unit") == "m"
    for key in ("centerline", "inner_boundary", "outer_boundary", "ring_polygons", "bus_polygons"):
        try:
            same_coordinates = same_coordinates and np.allclose(
                np.asarray(exported[key]), np.asarray(geometry[key]), rtol=1e-12, atol=1e-15
            )
        except (KeyError, ValueError, TypeError):
            same_coordinates = False
    if not same_coordinates or bundle.get("effective_config") != effective.input_dict():
        parser.error("导出的坐标或实际配置与重建结果不一致，请使用同一软件版本重新导出")
    if not effective.process.core_material or effective.process.sidewall_angle_deg != 90:
        parser.error("请先确认芯层材料库名称与垂直侧壁（90°）")
    lumapi_dir = os.environ.get("LUMAPI_PATH")
    if lumapi_dir:
        sys.path.insert(0, str(Path(lumapi_dir).resolve()))
    lumapi = importlib.import_module("lumapi")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with lumapi.FDTD(hide=not args.show) as session:
        session.switchtolayout()
        receipt = LumericalGeometryAdapter().build(session, geometry, effective.process)
        session.save(str(args.output.resolve()))
    print(json.dumps(receipt, indent=2))
    print("已保存几何工程；尚无仿真区域、BOX、包层、光源、监视器或运行结果。")


if __name__ == "__main__":
    main()
