"""Local HTTP application; scientific work stays in reusable core modules."""

import csv
import io
import json
from importlib.resources import files
from pathlib import Path
from typing import Literal

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from ringforge import __version__
from ringforge.analysis import AnalysisOptions, analyze_spectrum
from ringforge.config import config_hash, default_config
from ringforge.datasets import DatasetCatalog, ImportSpec
from ringforge.exports import geometry_bundle
from ringforge.geometry import apply_process_bias, generate_geometry
from ringforge.models import Model, ProjectConfig
from ringforge.plotting import PlotOptions, render_geometry, render_spectra
from ringforge.storage import ConflictError, ProjectStore

MEDIA = {
    "svg": "image/svg+xml",
    "png": "image/png",
    "pdf": "application/pdf",
    "json": "application/json",
    "csv": "text/csv",
    "yaml": "application/yaml",
}


class SaveRequest(Model):
    config: ProjectConfig
    revision: str


class GeometryRequest(Model):
    config: ProjectConfig
    view: Literal["top", "section"] = "top"
    centerline: bool = True


class AnalysisRequest(Model):
    dataset_ids: list[str] = Field(min_length=1, max_length=6)
    options: AnalysisOptions = Field(default_factory=AnalysisOptions)
    plot: PlotOptions = Field(default_factory=PlotOptions)


def attachment(content: bytes | str, fmt: str, name: str) -> Response:
    return Response(
        content,
        media_type=MEDIA[fmt],
        headers={"Content-Disposition": f'attachment; filename="{name}.{fmt}"'},
    )


def create_app(root: Path | str = ".") -> FastAPI:
    store = ProjectStore(Path(root))
    catalog = DatasetCatalog(store.root)
    app = FastAPI(title="RingForge Local API", version=__version__, docs_url=None, redoc_url=None)
    app.state.store, app.state.catalog = store, catalog
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        if request.method in ("PUT", "POST", "PATCH", "DELETE"):
            origin = request.headers.get("origin")
            if origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
                return JSONResponse({"detail": "仅允许工作台同源写入"}, status_code=403)
            length = request.headers.get("content-length", "0")
            if not length.isdigit() or int(length) > 4_000_000:
                return JSONResponse({"detail": "请求大小超过 4 MB"}, status_code=413)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'"
        )
        return response

    @app.exception_handler(ValueError)
    async def invalid_value(request: Request, exc: ValueError):
        return JSONResponse({"detail": str(exc)}, status_code=422)

    @app.exception_handler(ConflictError)
    async def conflict(request: Request, exc: ConflictError):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(KeyError)
    async def not_found(request: Request, exc: KeyError):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    def project_payload():
        config = store.current()
        return {
            "config": config.input_dict(),
            "revision": config_hash(config),
            "derived": {"slab_thickness_nm": config.process.slab_thickness_nm},
            "readiness": config.readiness(),
            "workspace": store.root.name,
            "version": __version__,
            "config_source": ".ringforge/project.yaml",
        }

    @app.get("/api/project")
    def get_project():
        return project_payload()

    @app.get("/api/defaults")
    def get_defaults():
        return default_config().input_dict()

    @app.put("/api/project")
    def save_project(body: SaveRequest):
        store.save(body.config, body.revision)
        return project_payload()

    @app.post("/api/project/export")
    def export_project(config: ProjectConfig):
        return attachment(
            yaml.safe_dump(config.input_dict(), sort_keys=False, allow_unicode=True),
            "yaml",
            "ringforge-project",
        )

    @app.post("/api/geometry")
    def preview(body: GeometryRequest):
        effective = apply_process_bias(body.config)
        geometry = generate_geometry(effective.geometry)
        return {
            "geometry": geometry,
            "config_hash": config_hash(body.config),
            "effective_config": effective.input_dict(),
            "svg": render_geometry(
                geometry, effective, view=body.view, centerline=body.centerline
            ).decode(),
        }

    @app.post("/api/geometry/export")
    def export_geometry(
        body: GeometryRequest, format: Literal["json", "svg", "png", "pdf"] = "json"
    ):
        effective = apply_process_bias(body.config)
        geometry = generate_geometry(effective.geometry)
        if format == "json":
            payload = geometry_bundle(body.config)
            return attachment(
                json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False),
                format,
                "ringforge-geometry",
            )
        return attachment(
            render_geometry(geometry, effective, format, body.view, body.centerline),
            format,
            "ringforge-geometry",
        )

    @app.get("/api/designs")
    def designs():
        return store.designs()

    @app.post("/api/designs")
    def save_design(config: ProjectConfig):
        return {"design_id": store.snapshot(config)}

    @app.get("/api/designs/{design_id}")
    def get_design(design_id: str):
        design = store.design(design_id)
        if design is None:
            raise HTTPException(404, "找不到设计快照")
        return design

    @app.get("/api/datasets")
    def datasets():
        return {
            "datasets": [s.summary() for s in catalog.datasets.values()],
            "errors": catalog.errors,
        }

    @app.post("/api/datasets/refresh")
    def refresh_datasets():
        catalog.refresh()
        return datasets()

    @app.post("/api/datasets/import")
    def import_dataset(spec: ImportSpec):
        return catalog.import_csv(spec).summary()

    def analysis_data(body: AnalysisRequest):
        return [catalog.get(key) for key in dict.fromkeys(body.dataset_ids)]

    @app.post("/api/analysis")
    def analyze(body: AnalysisRequest):
        spectra = analysis_data(body)
        return {
            "results": [analyze_spectrum(s, body.options) for s in spectra],
            "svg": render_spectra(spectra, body.plot).decode(),
        }

    @app.post("/api/analysis/export")
    def export_analysis(
        body: AnalysisRequest, format: Literal["json", "csv", "svg", "png", "pdf"] = "json"
    ):
        spectra = analysis_data(body)
        if format in ("svg", "png", "pdf"):
            return attachment(
                render_spectra(spectra, body.plot, format), format, "ringforge-spectra"
            )
        results = [analyze_spectrum(s, body.options) for s in spectra]
        if format == "json":
            return attachment(
                json.dumps(
                    {"results": results, "plot_options": body.plot.model_dump()},
                    ensure_ascii=False,
                    indent=2,
                    allow_nan=False,
                ),
                format,
                "ringforge-analysis",
            )
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(
            [
                "dataset_id",
                "source_sha256",
                "resonance_nm",
                "fwhm_nm",
                "sampled_q_unvalidated",
                "quality",
            ]
        )
        for result in results:
            for row in result["resonances"]:
                writer.writerow(
                    [
                        result["dataset"]["id"],
                        result["dataset"]["sha256"],
                        row["wavelength_nm"],
                        row["fwhm_nm"],
                        row["sampled_q"],
                        row["quality"],
                    ]
                )
        return attachment(stream.getvalue(), format, "ringforge-resonances")

    @app.get("/api/guide/{page}")
    def guide(page: Literal["quickstart", "interfaces", "architecture"]):
        return PlainTextResponse(files("ringforge").joinpath(f"guide/{page}.md").read_text("utf-8"))

    @app.get("/")
    def index():
        return {
            "service": "RingForge optional developer API",
            "version": __version__,
            "desktop_command": "ringforge desktop",
            "openapi": "/openapi.json",
        }

    return app
