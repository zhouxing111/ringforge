import json

import pytest


def test_project_save_reloads_and_stale_revision_fails(client):
    initial = client.get("/api/project").json()
    assert initial["derived"]["slab_thickness_nm"] == 90
    assert initial["readiness"]["simulation_ready"] is False
    initial["config"]["geometry"]["radius_um"] = 9
    response = client.put(
        "/api/project", json={"config": initial["config"], "revision": initial["revision"]}
    )
    assert response.status_code == 200
    assert client.get("/api/project").json()["config"]["geometry"]["radius_um"] == 9
    assert (
        client.put(
            "/api/project", json={"config": initial["config"], "revision": initial["revision"]}
        ).status_code
        == 409
    )


@pytest.mark.parametrize(
    "fmt,prefix", [("svg", b"<?xml"), ("png", b"\x89PNG"), ("pdf", b"%PDF"), ("json", b"{")]
)
def test_geometry_preview_and_export_formats(client, fmt, prefix):
    config = client.get("/api/defaults").json()
    response = client.post(f"/api/geometry/export?format={fmt}", json={"config": config})
    assert response.status_code == 200
    assert response.content.startswith(prefix)
    if fmt == "json":
        body = response.json()
        assert body["geometry"]["coordinate_unit"] == "m"
        assert body["config_hash"]


def test_invalid_config_returns_422_and_not_500(client):
    config = client.get("/api/defaults").json()
    config["process"]["etch_depth_nm"] = 300
    response = client.post("/api/geometry", json={"config": config})
    assert response.status_code == 422


def test_http_pipeline_import_analyze_and_snapshot(client):
    content = "wavelength_nm,through,drop\n" + "\n".join(
        f"{1500 + i},0.8,{0.5 if i == 10 else 0.01}" for i in range(21)
    )
    imported = client.post("/api/datasets/import", json={"filename": "test.csv", "text": content})
    assert imported.status_code == 200
    key = imported.json()["id"]
    result = client.post("/api/analysis", json={"dataset_ids": [key]})
    assert result.status_code == 200
    assert result.json()["results"][0]["resonance_count"] == 1
    for fmt in ("json", "csv", "svg", "png", "pdf"):
        response = client.post(f"/api/analysis/export?format={fmt}", json={"dataset_ids": [key]})
        assert response.status_code == 200
        assert len(response.content) > 100
    config = client.get("/api/defaults").json()
    saved = client.post("/api/designs", json=config).json()
    loaded = client.get("/api/designs/" + saved["design_id"]).json()
    assert loaded["config"] == config
    assert len(client.get("/api/designs").json()) == 1
    assert client.get("/api/designs/unknown").status_code == 404
    assert client.post("/api/analysis", json={"dataset_ids": ["unknown"]}).status_code == 404


def test_cross_origin_write_and_external_host_rejected(client):
    assert (
        client.post(
            "/api/datasets/refresh", headers={"Origin": "https://external.example"}
        ).status_code
        == 403
    )
    assert client.get("/api/project", headers={"Host": "external.example"}).status_code == 400


def test_optional_api_has_no_web_interface(client):
    assert client.get("/").status_code == 200
    assert client.get("/").json()["desktop_command"] == "ringforge desktop"
    assert client.get("/static/app.js").status_code == 404
    assert client.get("/docs").status_code == 404
    assert "/api/geometry" in client.get("/openapi.json").json()["paths"]
    for page in ("quickstart", "interfaces", "architecture"):
        assert client.get("/api/guide/" + page).status_code == 200
    assert client.get("/api/guide/unknown").status_code == 422


def test_export_json_is_strictly_serializable(client):
    config = client.get("/api/defaults").json()
    response = client.post("/api/geometry", json={"config": config, "view": "section"})
    assert response.status_code == 200
    json.dumps(response.json(), allow_nan=False)
