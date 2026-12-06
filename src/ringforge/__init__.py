"""Solver-independent microring infrastructure."""

__version__ = "0.2.0"

from ringforge.geometry import generate_geometry
from ringforge.models import GeometryConfig, ProjectConfig

__all__ = ["GeometryConfig", "ProjectConfig", "generate_geometry", "__version__"]
