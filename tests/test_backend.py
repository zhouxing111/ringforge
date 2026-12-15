import numpy as np
import pytest

from ringforge.backends import LumericalGeometryAdapter
from ringforge.geometry import generate_geometry
from ringforge.models import ProcessConfig


class RecordingSession:
    def __init__(self):
        self.objects = []

    def addpoly(self):
        self.objects.append({"kind": "polygon", "x": 2e-6, "y": -1e-6, "z": 1e-6})

    def addrect(self):
        self.objects.append({"kind": "rectangle"})

    def set(self, name, value):
        self.objects[-1][name] = value


def test_injected_session_receives_si_vertices_and_slab(project):
    data = project.input_dict()["process"]
    data.update(core_material="TEST_MATERIAL", sidewall_angle_deg=90)
    process = ProcessConfig.model_validate(data)
    session = RecordingSession()
    result = LumericalGeometryAdapter().build(session, generate_geometry(project.geometry), process)
    assert result["simulation_run"] is False
    assert len(session.objects) == 5
    assert session.objects[0]["z max"] == pytest.approx(90e-9)
    for obj in session.objects[1:]:
        assert obj["x"] == 0 and obj["y"] == 0
        assert obj["z min"] == pytest.approx(90e-9)
        assert obj["z max"] == pytest.approx(220e-9)
        assert np.max(np.abs(obj["vertices"])) < 20e-6


def test_unconfirmed_or_nonvertical_sidewalls_rejected_before_mutation(project):
    geometry = generate_geometry(project.geometry)
    session = RecordingSession()
    with pytest.raises(ValueError):
        LumericalGeometryAdapter().build(session, geometry, project.process)
    data = project.input_dict()["process"]
    data.update(core_material="TEST_MATERIAL", sidewall_angle_deg=85)
    with pytest.raises(NotImplementedError):
        LumericalGeometryAdapter().build(session, geometry, ProcessConfig.model_validate(data))
    assert session.objects == []
