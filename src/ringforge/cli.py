"""Stable terminal entry point with no browser or solver dependency in the core."""

import argparse
import importlib.util
import json
from pathlib import Path

import yaml

from ringforge import __version__
from ringforge.analysis import analyze_spectrum
from ringforge.config import atomic_write, default_config, load_config
from ringforge.datasets import DatasetCatalog
from ringforge.exports import geometry_bundle
from ringforge.geometry import apply_process_bias, generate_geometry
from ringforge.plotting import PlotOptions, render_geometry, render_spectra


def main():
    parser = argparse.ArgumentParser(prog="ringforge", description="微环研究基础设施")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")
    desktop = sub.add_parser("desktop", help="启动原生桌面客户端")
    desktop.add_argument("--workspace", type=Path, default=Path.cwd())
    api = sub.add_parser("api", help="可选开发者 HTTP 接口，无网页界面")
    api.add_argument("--workspace", type=Path, default=Path.cwd())
    api.add_argument("--port", type=int, default=8765)
    init = sub.add_parser("init", help="写出默认配置，不覆盖已有文件")
    init.add_argument("path", type=Path)
    validate = sub.add_parser("validate", help="检查配置、扰动后几何")
    validate.add_argument("config", type=Path)
    geom = sub.add_parser("geometry", help="生成 JSON 或 SVG / PNG / PDF")
    geom.add_argument("config", type=Path)
    geom.add_argument("--output", type=Path, required=True)
    analyze = sub.add_parser("analyze", help="使用与前端相同的分析和绘图代码")
    analyze.add_argument("--workspace", type=Path, default=Path.cwd())
    analyze.add_argument("--dataset", required=True, help="数据集 ID，可用 datasets 查询")
    analyze.add_argument("--output", type=Path, required=True)
    catalog = sub.add_parser("datasets", help="列出自动发现的数据集 ID")
    catalog.add_argument("--workspace", type=Path, default=Path.cwd())
    sub.add_parser("doctor", help="检查本地环境，不启动求解器")
    benchmarks = sub.add_parser("benchmarks", help="列出或导出 C-band 3×2 几何基准，不运行求解器")
    benchmarks.add_argument("--output", type=Path, help="导出六个设计及 42 个几何工况到新的目录")
    orthogonal = sub.add_parser("orthogonal", help="按四因素五水平 L25 生成 25 或 150 个独立工况")
    orthogonal.add_argument("--config", type=Path, help="名义参数；省略时使用内置默认值")
    orthogonal.add_argument("--spec", type=Path, help="误差水平、线宽作用范围与排序设置 JSON")
    orthogonal.add_argument("--pilot", action="store_true", help="六组基准形状分别生成，共 150 组")
    orthogonal.add_argument("--output", type=Path, required=True, help="新的导出目录，不覆盖结果")
    args = parser.parse_args()
    try:
        if args.command in (None, "desktop"):
            from ringforge.desktop.application import launch

            raise SystemExit(launch(getattr(args, "workspace", Path.cwd())))
        elif args.command == "api":
            import uvicorn

            from ringforge.server import create_app

            print(f"RingForge developer API {__version__} · http://127.0.0.1:{args.port}")
            uvicorn.run(create_app(args.workspace), host="127.0.0.1", port=args.port)
        elif args.command == "init":
            if args.path.exists():
                parser.error("目标已存在；init 不覆盖已有配置")
            atomic_write(
                args.path,
                yaml.safe_dump(default_config().input_dict(), sort_keys=False, allow_unicode=True),
            )
            print(args.path.resolve())
        elif args.command in ("geometry", "validate"):
            config = load_config(args.config)
            effective = apply_process_bias(config)
            geometry = generate_geometry(effective.geometry)
            if args.command == "validate":
                print(
                    json.dumps(
                        {"checks": geometry["validation"], "readiness": config.readiness()},
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                fmt = args.output.suffix.lstrip(".").lower()
                args.output.parent.mkdir(parents=True, exist_ok=True)
                if fmt == "json":
                    atomic_write(
                        args.output, json.dumps(geometry_bundle(config), indent=2, allow_nan=False)
                    )
                else:
                    args.output.write_bytes(render_geometry(geometry, effective, fmt))
                print(args.output.resolve())
        elif args.command == "datasets":
            cat = DatasetCatalog(args.workspace)
            print(
                json.dumps(
                    {
                        "datasets": [s.summary() for s in cat.datasets.values()],
                        "errors": cat.errors,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        elif args.command == "analyze":
            spectrum = DatasetCatalog(args.workspace).get(args.dataset)
            args.output.mkdir(parents=True, exist_ok=True)
            result = analyze_spectrum(spectrum)
            atomic_write(
                args.output / "metrics.json", json.dumps(result, ensure_ascii=False, indent=2)
            )
            (args.output / "spectra.svg").write_bytes(render_spectra([spectrum], PlotOptions()))
            print(args.output.resolve())
        elif args.command == "benchmarks":
            from ringforge.benchmarks import export_pilot, pilot_manifest

            if args.output:
                report = export_pilot(args.output)
                print(
                    json.dumps(
                        {
                            "output": str(args.output.resolve()),
                            "geometry_case_count": report["geometry_case_count"],
                            "solver_executed": report["solver_executed"],
                        },
                        ensure_ascii=False,
                        indent=2,
                    )
                )
            else:
                print(json.dumps(pilot_manifest(), ensure_ascii=False, indent=2))
        elif args.command == "orthogonal":
            from ringforge.experiments import (
                OrthogonalSpec,
                export_orthogonal_batch,
                generate_orthogonal_batch,
                orthogonal_baselines,
            )

            nominal = load_config(args.config) if args.config else default_config()
            spec = (
                OrthogonalSpec.model_validate_json(args.spec.read_text("utf-8"))
                if args.spec
                else OrthogonalSpec()
            )
            batch = generate_orthogonal_batch(orthogonal_baselines(nominal, pilot=args.pilot), spec)
            report = export_orthogonal_batch(batch, args.output)
            print(
                json.dumps(
                    {
                        "output": str(args.output.resolve()),
                        "batch_id": batch.batch_id,
                        "case_count": report["case_count"],
                        "solver_executed": False,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        elif args.command == "doctor":
            print(
                json.dumps(
                    {
                        "version": __version__,
                        "lumapi_discoverable": importlib.util.find_spec("lumapi") is not None,
                        "solver_tested": False,
                        "target_solver_os": "Windows",
                        "note": "几何与分析可独立运行；完整 FDTD 模板尚待工作站验收",
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
    except (ValueError, KeyError, OSError, yaml.YAMLError) as exc:
        parser.exit(2, f"错误：{exc}\n")


if __name__ == "__main__":
    main()
