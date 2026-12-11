"""Application factory (Requirements 14.2, 14.4, 18.3)."""
import importlib
import pkgutil
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from blast_radius import api
from blast_radius.config import Settings
from blast_radius.db.repo import Repository
from blast_radius.db.worker import DbWorker
from blast_radius.errors import install_error_handlers
from blast_radius.logging_setup import install_request_logging


def discover_routers() -> list[APIRouter]:
    """Import every ``api/routes_*`` module and collect its ``router`` (sorted by name)."""
    routers: list[APIRouter] = []
    for info in sorted(pkgutil.iter_modules(api.__path__), key=lambda m: m.name):
        if not info.name.startswith("routes_"):
            continue
        module = importlib.import_module(f"{api.__name__}.{info.name}")
        router = getattr(module, "router", None)
        if isinstance(router, APIRouter):
            routers.append(router)
    return routers


def create_app(settings: Settings | None = None, *, worker: DbWorker | None = None) -> FastAPI:
    """Build the app. A pre-started ``worker`` may be passed; otherwise the lifespan starts one."""
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if worker is not None:
            repo = Repository(worker)
        else:
            repo = await Repository.open(settings.store_path, read_only=settings.read_only)
        if not settings.read_only:
            await repo.ensure_schema()
        app.state.repo = repo
        try:
            yield
        finally:
            await repo.close()

    app = FastAPI(title="Blast Radius", lifespan=lifespan)
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    install_error_handlers(app)
    install_request_logging(app)
    for router in discover_routers():
        app.include_router(router, prefix="/api")
    mount_frontend(app, Path(settings.static_dir))
    return app


def mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built UI when ``frontend/dist`` exists; unknown non-API paths get index.html."""
    index = dist / "index.html"
    if not index.is_file():
        return
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.api_route("/{full_path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def spa(full_path: str) -> FileResponse:
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404)
        return FileResponse(index)
