"""FastAPI application factory."""

import asyncio
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Literal

import structlog
from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app import __version__
from app.api import detections, http, stream, videos
from app.api.errors import install_error_handlers
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.services.processor import FrameProcessor
from app.services.registry import SessionRegistry
from app.services.videos import VideoService
from app.vision.detector import failure_reason, load_detector
from app.vision.interface import Detector

DetectorFactory = Callable[[Settings], Detector]
SWEEP_INTERVAL_S = 1


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    version: str = __version__


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]
    model: Literal["loaded", "unavailable"]
    device: str | None = None
    model_version: str | None = None
    reason: str | None = None


def default_detector(settings: Settings) -> Detector:
    return load_detector(
        settings.weights_path,
        settings.weights_sha256,
        settings.device,
        settings.image_size,
        settings.vehicle_classes,
    )


async def sweep_forever(registry: SessionRegistry, videos: VideoService) -> None:
    while True:
        await asyncio.sleep(SWEEP_INTERVAL_S)
        registry.sweep()
        videos.sweep()


def create_app(
    settings: Settings | None = None, detector_factory: DetectorFactory = default_detector
) -> FastAPI:
    config = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(config.log_level, config.log_json)
        log = structlog.get_logger()
        processor: FrameProcessor | None = None
        failure: str | None = None
        started = time.perf_counter()
        try:
            processor = FrameProcessor(await run_in_threadpool(detector_factory, config))
            log.info(
                "model_loaded",
                version=processor.details.version,
                device=processor.device,
                load_ms=round((time.perf_counter() - started) * 1e3),
            )
        except Exception as error:
            failure = failure_reason(error)
            # Stay alive so operators can see the not-ready state; the log has the cause.
            log.exception("model_load_failed", reason=failure)
        app.state.processor = processor
        app.state.model_failure = failure
        video_service: VideoService = app.state.videos
        video_service.clear()
        tasks = [asyncio.create_task(sweep_forever(app.state.registry, video_service))]
        if processor is not None:
            tasks.append(asyncio.create_task(video_service.run(processor)))
        yield
        app.state.registry.close()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        video_service.clear()
        app.state.processor = None
        if processor is not None:
            await run_in_threadpool(processor.close)

    app = FastAPI(title="RoadLens AI", version=__version__, lifespan=lifespan)
    app.state.settings = config
    app.state.registry = SessionRegistry(
        config.max_live_sessions,
        config.reconnect_grace_s,
        config.counting_dead_band,
        congestion=config.congestion,
    )
    app.state.videos = VideoService(
        app.state.registry, config.upload_folder, config.max_videos, config.video_time_limit_s
    )
    app.state.live_connections = 0
    app.state.workspace_limiter = http.WorkspaceLimiter(config.workspaces_per_minute)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.allowed_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    install_error_handlers(app)
    app.include_router(http.router)
    app.include_router(stream.router)
    app.include_router(videos.router)
    if config.image_endpoint:
        app.state.image_slot = asyncio.Lock()
        app.include_router(detections.router)

    @app.get("/health/live")
    async def live() -> Health:
        return Health()

    @app.get("/health/ready", responses={503: {"model": Readiness}})
    async def ready(request: Request, response: Response) -> Readiness:
        processor = request.app.state.processor
        if processor is None:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return Readiness(
                status="unavailable",
                model="unavailable",
                reason=request.app.state.model_failure,
            )
        return Readiness(
            status="ready",
            model="loaded",
            device=processor.device,
            model_version=processor.details.version,
        )

    return app
