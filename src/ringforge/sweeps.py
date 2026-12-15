"""Nominal models and their manufacturing-tolerance families."""

from decimal import Decimal, InvalidOperation
from itertools import product
from math import prod

from ringforge.config import config_hash
from ringforge.experiments import OrthogonalSpec, generate_orthogonal_batch
from ringforge.exports import geometry_bundle
from ringforge.models import ProjectConfig

PARAMETERS = {
    "geometry.radius_um": ("半径", "µm"),
    "geometry.gap_nm": ("耦合间隙", "nm"),
    "geometry.width_nm": ("环线宽", "nm"),
    "geometry.bus_width_nm": ("总线宽", "nm"),
    "geometry.delta_width_nm": ("增宽", "nm"),
    "geometry.axis_ratio": ("椭圆轴比", ""),
    "geometry.straight_length_um": ("跑道直段长度", "µm"),
    "geometry.shape_factor": ("分布指数", ""),
    "process.etch_depth_nm": ("刻蚀深度", "nm"),
    "process.silicon_thickness_nm": ("顶硅厚度", "nm"),
}
ERROR_PATHS = {
    "radius": ("geometry.radius_um", 0.001),
    "gap": ("geometry.gap_nm", 1.0),
    "width": ("geometry.width_nm", 1.0),
    "etch": ("process.etch_depth_nm", 1.0),
}


def range_values(start, stop, step):
    """Include stop only when it falls exactly on the step grid."""
    try:
        a, b, d = (Decimal(str(x)) for x in (start, stop, step))
    except InvalidOperation as exc:
        raise ValueError("起止值与步长必须为数字") from exc
    if not all(x.is_finite() for x in (a, b, d)) or d == 0:
        raise ValueError("起止值与步长必须有限，步长不能为零")
    if (b - a) * d < 0:
        raise ValueError("步长方向与起止范围不一致")
    count = int((b - a) / d) + 1
    if count > 1000:
        raise ValueError("单个参数最多 1000 点")
    return [float(a + i * d) for i in range(count)]


def sweep_size(axes, errors, mode):
    paths = [a["parameter"] for a in axes]
    if len(set(paths)) != len(paths) or any(p not in PARAMETERS for p in paths):
        raise ValueError("型号参数重复或不支持；材料与 BOX 由模板管理")
    models = prod(len(range_values(a["start"], a["stop"], a["step"])) for a in axes)
    levels = {
        key: range_values(**errors.get(key, {"start": 0, "stop": 0, "step": 1}))
        for key in ERROR_PATHS
    }
    if mode == "l25":
        OrthogonalSpec(levels_nm=levels)
        cases = 25
    elif mode == "cartesian":
        cases = prod(len(v) for v in levels.values())
        if any(0 not in v for v in levels.values()):
            cases += 1
    elif mode == "nominal":
        cases = 1
    else:
        raise ValueError("未知扫描方式")
    if models * cases > 1000:
        raise ValueError(f"共 {models} 个型号 × {cases} 组 = {models * cases}，超过 1000 组")
    return models, cases, levels


def generate_model_families(config: ProjectConfig, axes, errors, mode="cartesian"):
    models_count, per_model, levels = sweep_size(axes, errors, mode)
    if config.experiment is not None or any(config.variation.model_dump().values()):
        raise ValueError("请先解除已有 L25 记录并将制造扰动归零，避免重复叠加误差")
    axes_levels = [range_values(a["start"], a["stop"], a["step"]) for a in axes]
    entries, models, conditions = [], [], []
    for number, values in enumerate(product(*axes_levels), 1):
        model_id = f"model_{number:04d}"
        data = config.input_dict()
        nominal_parameters = dict(zip([a["parameter"] for a in axes], values))
        for path, value in nominal_parameters.items():
            section, key = path.split(".")
            data[section][key] = value
        baseline = ProjectConfig.model_validate(data)
        geometry_bundle(baseline)
        models.append(
            {
                "model_id": model_id,
                "config": baseline.input_dict(),
                "config_hash": config_hash(baseline),
                "parameters": nominal_parameters,
            }
        )
        if mode == "l25":
            batch = generate_orthogonal_batch(
                {model_id: baseline}, OrthogonalSpec(levels_nm=levels)
            )
            candidates = [(case.config, case.config.experiment.offsets_nm) for case in batch.cases]
        else:
            offsets = [dict(zip(ERROR_PATHS, v)) for v in product(*levels.values())]
            if mode == "nominal":
                offsets = []
            offsets = [{key: 0.0 for key in ERROR_PATHS}] + [v for v in offsets if any(v.values())]
            candidates = []
            for offset in offsets:
                data = baseline.input_dict()
                for factor, delta in offset.items():
                    path, scale = ERROR_PATHS[factor]
                    section, key = path.split(".")
                    data[section][key] += delta * scale
                candidates.append((ProjectConfig.model_validate(data), offset))
        for index, (candidate, offset) in enumerate(candidates, 1):
            try:
                geometry_bundle(candidate)
            except (ValueError, NotImplementedError) as exc:
                raise ValueError(f"{model_id} 第 {index} 组：{exc}") from exc
            case_id = "nominal" if not any(offset.values()) else f"variant_{index:04d}"
            entries.append((candidate, f"{model_id} / {case_id}"))
            conditions.append({"model_id": model_id, "case_id": case_id, "offsets_nm": offset})
    recipe = {
        "design": mode,
        "base_project": config.input_dict(),
        "model_count": models_count,
        "cases_per_model": per_model,
        "count": len(entries),
        "axes": axes,
        "errors_nm": errors,
        "models": models,
        "conditions": conditions,
        "endpoint_rule": "include stop only when on step grid",
    }
    return entries, recipe
