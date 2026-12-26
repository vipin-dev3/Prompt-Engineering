"""FastAPI application entrypoint for PromptStudio (`local` and read-only `demo` modes)."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from promptstudio.api.routes.assistant import router as assistant_router
from promptstudio.api.routes.compare import router as compare_router
from promptstudio.api.routes.datasets import router as datasets_router
from promptstudio.api.routes.evals import router as evals_router
from promptstudio.api.routes.health import router as health_router
from promptstudio.api.routes.injection import router as injection_router
from promptstudio.api.routes.labs import router as labs_router
from promptstudio.api.routes.optimizer import router as optimizer_router
from promptstudio.api.routes.playground import router as playground_router
from promptstudio.api.routes.prompts import router as prompts_router
from promptstudio.api.routes.templates import router as templates_router
from promptstudio.core.config import Settings, get_settings
from promptstudio.core.demo_data import load_demo_data_into_db
from promptstudio.data.seed_datasets import ensure_seed_datasets
from promptstudio.storage.db import init_db

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "web"

DEMO_FORBIDDEN_DETAIL = "Public demo mode is read-only. Run locally to try this with your own key."


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        init_db(cfg.resolved_db_path)
        ensure_seed_datasets(cfg.resolved_db_path)
        if cfg.is_demo:
            load_demo_data_into_db(cfg.resolved_db_path, cfg.resolved_demo_data_dir)
        yield

    application = FastAPI(
        title="PromptStudio",
        description="Evidence-based Prompt Engineering Workbench",
        version="0.1.0",
        lifespan=lifespan,
    )

    if settings is not None:
        application.dependency_overrides[get_settings] = lambda: settings

    application.add_middleware(GZipMiddleware, minimum_size=500)

    @application.middleware("http")
    async def enforce_demo_read_only(request: Request, call_next):
        if cfg.is_demo and request.method.upper() not in ("GET", "HEAD", "OPTIONS"):
            return JSONResponse(status_code=403, content={"detail": DEMO_FORBIDDEN_DETAIL})
        return await call_next(request)

    @application.middleware("http")
    async def add_static_cache_headers(request: Request, call_next):
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/static/fonts/"):
            response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        elif path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "public, max-age=3600")
        return response

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"] if not cfg.is_demo else ["GET", "OPTIONS"],
        allow_headers=["Content-Type"],
    )

    application.include_router(health_router)
    application.include_router(optimizer_router)
    application.include_router(playground_router)
    application.include_router(prompts_router)
    application.include_router(datasets_router)
    application.include_router(evals_router)
    application.include_router(compare_router)
    application.include_router(labs_router)
    application.include_router(assistant_router)
    application.include_router(injection_router)
    application.include_router(templates_router)

    static_dir = WEB_DIR / "static"
    if static_dir.exists():
        application.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @application.get("/", include_in_schema=False)
    async def serve_index() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-store"})

    @application.get("/about", include_in_schema=False)
    async def serve_about() -> FileResponse:
        return FileResponse(WEB_DIR / "index.html", headers={"Cache-Control": "no-store"})

    return application


app = create_app()

if __name__ == "__main__":
    import uvicorn

    cfg = get_settings()
    uvicorn.run(
        "promptstudio.api.main:app",
        host=cfg.host,
        port=cfg.port,
        reload=False,
    )
