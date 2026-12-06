"""The same geometry exchange envelope for every user-facing export."""

from ringforge import __version__
from ringforge.config import config_hash
from ringforge.geometry import apply_process_bias, generate_geometry
from ringforge.models import ProjectConfig


def geometry_bundle(config: ProjectConfig) -> dict:
    effective = apply_process_bias(config)
    return {
        "schema_version": "1.0",
        "software_version": __version__,
        "config_hash": config_hash(config),
        "config": config.input_dict(),
        "effective_config": effective.input_dict(),
        "geometry": generate_geometry(effective.geometry),
    }
