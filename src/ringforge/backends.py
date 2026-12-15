"""No commercial modules are imported by the core. Inject a licensed Windows session."""

from typing import Protocol

import numpy as np

from ringforge.models import ProcessConfig


class GeometrySession(Protocol):
    def addpoly(self): ...
    def addrect(self): ...
    def set(self, name: str, value): ...


class LumericalGeometryAdapter:
    """Populate geometry in an already-open layout session; does not run a solver."""

    def build(self, session: GeometrySession, geometry: dict, process: ProcessConfig):
        if geometry.get("coordinate_unit") != "m":
            raise ValueError("求解器接口只接受以 m 为单位的 Geometry 1.0")
        if not process.core_material:
            raise ValueError("请先填写工作站材料库中的 core_material 名称")
        if process.sidewall_angle_deg is None:
            raise ValueError("请先确认侧壁角")
        if process.sidewall_angle_deg != 90:
            raise NotImplementedError("挤出适配器仅支持已确认的 90° 侧壁")
        polygons = [*geometry["ring_polygons"], *geometry["bus_polygons"]]
        if process.slab_thickness_nm > 0:
            all_points = np.vstack([np.asarray(p) for p in polygons])
            minimum, maximum = all_points.min(axis=0), all_points.max(axis=0)
            session.addrect()
            session.set("name", "rf_slab")
            for axis in ("x", "y", "z"):
                session.set(axis, 0.0)
            for axis, i in (("x", 0), ("y", 1)):
                session.set(f"{axis} min", float(minimum[i] - 1e-6))
                session.set(f"{axis} max", float(maximum[i] + 1e-6))
            session.set("z min", 0.0)
            session.set("z max", process.slab_thickness_nm * 1e-9)
            session.set("material", process.core_material)
        for i, polygon in enumerate(polygons):
            session.addpoly()
            session.set("name", f"rf_polygon_{i:02d}")
            for axis in ("x", "y", "z"):
                session.set(axis, 0.0)
            session.set("vertices", np.asarray(polygon))
            session.set("z min", process.slab_thickness_nm * 1e-9)
            session.set("z max", process.silicon_thickness_nm * 1e-9)
            session.set("material", process.core_material)
        return {
            "objects_created": len(polygons) + int(process.slab_thickness_nm > 0),
            "simulation_run": False,
            "coordinate_unit": "m",
        }
