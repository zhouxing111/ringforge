import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from fastapi.testclient import TestClient

from ringforge.config import default_config
from ringforge.server import create_app


@pytest.fixture
def project():
    return default_config()


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as session:
        yield session
