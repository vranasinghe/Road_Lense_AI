"""FastAPI application factory."""

import asyncio
import hmac
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Literal

import structlog
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app import __version__
from app.api import detections, history, http, stream, videos
from app.api.errors import install_error_handlers
from app.api.guard import Guard, VisitorLimiter
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.metrics import Metrics
from app.core.resources import cpu_limit, memory
from app.repositories.history import HistoryStore
from app.repositories.records import ModelRef
from app.services.processor import FrameProcessor
from app.services.recorder import Recorder
from app.services.registry import SessionRegistry
from app.services.videos import VideoService
from app.vision.detector import failure_reason, load_detector
from app.vision.interface import Detector

DetectorFactory = Callable[[Settings], Detector]
SWEEP_INTERVAL_S = 1
HistoryState = Literal["available", "unavailable", "off"]


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    version: str = __version__


class About(BaseModel):
    """What is running, so that the exact source can be found, and what a visitor may use."""

    version: str = __version__
    commit: str | None
    source_url: str | None
    host_notice: str | None
    max_live_sessions: int
    live_time_limit_s: float | None


class Readiness(BaseModel):
    status: Literal["ready", "unavailable"]
    model: Literal["loaded", "unavailable"]
    device: str | None = None
    history: HistoryState = "off"
    model_version: str | None = None
    reason: str | None = None
    unavailable_model: str | None = Field(
        default=None,
        description="The chosen version, when it could not be loaded and the baseline runs instead",
    )


def default_detector(settings: Settings) -> Detector:
    """Load the chosen version. If that fails, go back to the pretrained baseline."""
    try:
        return _load(settings)
    except Exception as error:
        baseline = settings.baseline()
        if baseline is None:
            raise
        structlog.get_logger().exception(
            "model_failed_using_baseline", version=settings.model, reason=failure_reason(error)
        )
        return _load(baseline)


def _load(settings: Settings) -> Detector:
    return load_detector(
        settings.weights_path,
        settings.weights_sha256,
        settings.device,
        settings.image_size,
        settings.vehicle_classes,
    )


def add_gauges(app: FastAPI, metrics: Metrics) -> None:
    state = app.state
    metrics.gauge("live_sessions", "Camera sessions in use", lambda: state.registry.live_count)
    metrics.gauge("live_connections", "Open live connections", lambda: state.live_connections)
    metrics.gauge("videos_active", "Uploaded videos held", lambda: state.videos.active_count)
    metrics.gauge(
        "model_ready",
        "1 if the model is loaded",
        lambda: getattr(state, "processor", None) is not None,
    )
    metrics.gauge(
        "history_ready",
        "1 if sessions can be saved",
        lambda: state.recorder is not None and state.recorder.available,
    )
    metrics.gauge(
        "memory_share",
        "Share of the container's memory in use, or 0 without a limit",
        lambda: used.share if (used := memory()) else 0,
    )


async def sweep_forever(registry: SessionRegistry, videos: VideoService, limit: float) -> None:
    log = structlog.get_logger()
    while True:
        await asyncio.sleep(SWEEP_INTERVAL_S)
        registry.sweep()
        videos.sweep()
        used = memory()
        full = used is not None and used.share > limit
        if full != registry.memory_full:
            registry.memory_full = full
            if used is not None:
                (log.warning if full else log.info)(
                    "memory_high" if full else "memory_normal", used=used.used, limit=used.limit
                )


def create_app(
    settings: Settings | None = None, detector_factory: DetectorFactory = default_detector
) -> FastAPI:
    config = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging(config.log_level, config.log_json)
        log = structlog.get_logger()
        log.info(
            "service_starting",
            version=__version__,
            commit=config.commit or None,
            environment=config.environment,
            processors=cpu_limit(),
        )
        processor: FrameProcessor | None = None
        failure: str | None = None
        started = time.perf_counter()
        try:
            processor = FrameProcessor(
                await run_in_threadpool(detector_factory, config), metrics.inference_ms.observe
            )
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
        recorder: Recorder | None = app.state.recorder
        if recorder is not None:
            if processor is not None:
                d = processor.details
                recorder.model = ModelRef(d.name, d.version, d.sha256, d.license)
            recorder.start()
        tasks = [
            asyncio.create_task(
                sweep_forever(app.state.registry, video_service, config.max_memory_share)
            )
        ]
        if processor is not None:
            tasks.append(asyncio.create_task(video_service.run(processor)))
        yield
        log.info("service_stopping", live_sessions=app.state.registry.live_count)
        app.state.registry.close()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if recorder is not None:
            await recorder.close()
        video_service.clear()
        app.state.processor = None
        if processor is not None:
            await run_in_threadpool(processor.close)
        log.info("service_stopped")

    development = config.environment == "development"
    app = FastAPI(
        title="RoadLens AI",
        version=__version__,
        lifespan=lifespan,
        openapi_url="/openapi.json" if development else None,  # /docs loads scripts from elsewhere
    )
    metrics = app.state.metrics = Metrics()
    app.state.settings = config
    app.state.recorder = None
    if (url := config.connection_url) is not None:
        app.state.recorder = Recorder(
            HistoryStore(url),
            config.save_interval_s,
            config.retention_days,
        )
    app.state.registry = SessionRegistry(
        config.max_live_sessions,
        config.reconnect_grace_s,
        config.counting_dead_band,
        congestion=config.congestion,
        observer=app.state.recorder,
        time_limit_s=config.live_time_limit_s,
        max_per_visitor=config.max_sessions_per_visitor,
    )
    app.state.videos = VideoService(
        app.state.registry,
        config.upload_folder,
        config.max_videos,
        config.video_time_limit_s,
        config.max_sessions_per_visitor,
    )
    app.state.videos.on_finished = lambda status: metrics.videos.labels(status).inc()
    app.state.live_connections = 0
    app.state.workspace_limiter = VisitorLimiter(config.workspaces_per_minute)
    app.state.connection_limiter = VisitorLimiter(config.connections_per_minute)
    add_gauges(app, metrics)
    app.add_middleware(Guard, metrics=metrics, per_minute=config.requests_per_minute)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.allowed_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    install_error_handlers(app)
    app.include_router(http.router)
    app.include_router(history.router)
    app.include_router(stream.router)
    app.include_router(videos.router)
    if config.image_endpoint:
        app.state.image_slot = asyncio.Lock()
        app.include_router(detections.router)

    @app.get("/api/v1/about")
    async def about() -> About:
        return About(
            commit=config.commit or None,
            source_url=config.source_url or None,
            host_notice=config.host_notice or None,
            max_live_sessions=config.max_live_sessions,
            live_time_limit_s=config.live_time_limit_s or None,
        )

    if config.metrics_token is not None:
        expected = f"Bearer {config.metrics_token.get_secret_value()}".encode()

        @app.get("/metrics", include_in_schema=False)
        async def read_metrics(request: Request) -> Response:
            given = request.headers.get("authorization", "").encode()
            if not hmac.compare_digest(given, expected):
                raise HTTPException(401, "A valid token is required")
            return Response(metrics.text(), media_type="text/plain; version=0.0.4")

    @app.get("/health/live")
    async def live() -> Health:
        return Health()

    @app.get("/health/ready", responses={503: {"model": Readiness}})
    async def ready(request: Request, response: Response) -> Readiness:
        processor = request.app.state.processor
        recorder: Recorder | None = request.app.state.recorder
        # History is not needed for monitoring, so losing it does not make the server unready.
        history: HistoryState = "off"
        if recorder is not None:
            history = "available" if recorder.available else "unavailable"
        if processor is None:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return Readiness(
                status="unavailable",
                model="unavailable",
                reason=request.app.state.model_failure,
                history=history,
            )
        wanted: str | None = request.app.state.settings.recorded_model
        return Readiness(
            status="ready",
            model="loaded",
            device=processor.device,
            model_version=processor.details.version,
            history=history,
            unavailable_model=wanted if wanted != processor.details.version else None,
        )

    return app
