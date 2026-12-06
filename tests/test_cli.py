import json
import subprocess
import sys

from ringforge.config import config_hash, default_config


def test_cli_exchange_roundtrip_matches_shared_contract(tmp_path):
    config = tmp_path / "project.yaml"
    output = tmp_path / "geometry.json"
    subprocess.run([sys.executable, "-m", "ringforge.cli", "init", str(config)], check=True)
    subprocess.run(
        [sys.executable, "-m", "ringforge.cli", "geometry", str(config), "--output", str(output)],
        check=True,
    )
    bundle = json.loads(output.read_text())
    assert bundle["config_hash"] == config_hash(default_config())
    assert bundle["geometry"]["coordinate_unit"] == "m"
    assert bundle["config"] == default_config().input_dict()
    refused = subprocess.run(
        [sys.executable, "-m", "ringforge.cli", "init", str(config)], capture_output=True
    )
    assert refused.returncode == 2
