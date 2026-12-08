"""Solver-independent microring infrastructure."""

__version__ = "0.3.1"

from ringforge.geometry import generate_geometry
from ringforge.models import GeometryConfig, ProjectConfig

__all__ = ["GeometryConfig", "ProjectConfig", "generate_geometry", "__version__"]
