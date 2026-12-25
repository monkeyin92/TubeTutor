"""FastAPI application entrypoint for TubeTutor."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import PROJECT_ROOT, get_settings
from app.db import Database
from app.pipeline.image_gen import ImageService
from app.pipeline.llm import LLMClient
from app.pipeline.runner import PipelineManager
from app.pipeline.tts import TTSService
from app.routers import courses, health, playlists, settings as settings_router, study
from app.settings_store import SettingsManager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("tubetutor")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.ensure_dirs()
    db = Database(settings.db_path)
    interrupted = db.mark_interrupted_courses_failed()
    if interrupted:
        logger.info("Marked %d interrupted course(s) as resumable", interrupted)

    settings_manager = SettingsManager(db, settings)
    eff_settings = settings_manager.to_effective_settings()
    llm = LLMClient(settings=eff_settings, settings_manager=settings_manager)
    tts = TTSService(eff_settings, settings_manager=settings_manager)
    image_service = ImageService(settings_manager)
    pipeline = PipelineManager(
        db,
        eff_settings,
        llm,
        settings_manager=settings_manager,
        image_service=image_service,
    )

    app.state.settings = eff_settings
    app.state.settings_manager = settings_manager
    app.state.db = db
    app.state.llm = llm
    app.state.tts = tts
    app.state.image_service = image_service
    app.state.pipeline = pipeline

    yield

    # Cancel active background tasks gracefully on shutdown
    for cid in list(pipeline._tasks.keys()):
        await pipeline.cancel_course(cid)


def create_app() -> FastAPI:
    app = FastAPI(
        title="TubeTutor API",
        version="0.1.0",
        description="Local AI video lossless deep-lecture teaching workbench",
        lifespan=lifespan,
    )

    # Always use 127.0.0.1 origins (system proxy intercepts localhost)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:5173",
            "http://127.0.0.1:4173",
            "http://127.0.0.1:8000",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(settings_router.router)
    app.include_router(courses.router)
    app.include_router(playlists.router)
    app.include_router(study.router)

    # Optional SPA static serving when frontend/dist exists (--prod mode)
    dist_dir = PROJECT_ROOT / "frontend" / "dist"
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                from fastapi import HTTPException

                raise HTTPException(status_code=404, detail="Not Found")
            candidate = (dist_dir / full_path).resolve()
            if full_path and dist_dir.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            index_file = dist_dir / "index.html"
            if index_file.is_file():
                return FileResponse(index_file)
            return {"status": "ok", "service": "TubeTutor"}

    return app


app = create_app()
