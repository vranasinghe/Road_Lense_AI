"""Errors as application/problem+json. Messages never include internal details."""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.api.detections import InferenceFailedError
from app.repositories.reads import NoClockError, TooManyBucketsError
from app.services.recorder import HistoryUnavailableError
from app.services.registry import (
    ServerFullError,
    SessionNotFoundError,
    SessionRunningError,
    UnauthorizedError,
)
from app.services.videos import VideoError, VideoStateError
from app.vision.preprocessing import ImageError


def problem(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(
        {
            "type": "about:blank",
            "title": HTTPStatus(status).phrase,
            "status": status,
            "code": code,
            "detail": detail,
        },
        status_code=status,
        media_type="application/problem+json",
        headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
    )


DOMAIN_ERRORS: dict[type[Exception], tuple[int, str, str]] = {
    UnauthorizedError: (401, "unauthorized", "A valid workspace token is required"),
    SessionNotFoundError: (404, "session_not_found", "No such session"),
    SessionRunningError: (409, "session_running", "Stop the session before deleting it"),
    VideoStateError: (409, "video_state", "The session is not in a state that allows this"),
    ServerFullError: (429, "server_full", "The server is busy. Try again soon"),
    HistoryUnavailableError: (503, "history_unavailable", "Saved history is not available now"),
    TooManyBucketsError: (422, "range_too_long", "Choose a longer interval or a shorter range"),
    NoClockError: (422, "no_clock_time", "The recording time of a video file is unknown"),
    InferenceFailedError: (500, "inference_failed", "The model failed on this image"),
}

IMAGE_ERRORS: dict[str, tuple[int, str]] = {
    "image_too_large": (413, "The file is over 8 MB"),
    "unsupported_image": (415, "Send a still JPEG, PNG or WebP image with 8 bits per channel"),
    "bad_image": (422, "The image is damaged or incomplete"),
    "bad_dimensions": (422, "Each side must be 32 to 4096 pixels"),
}


VIDEO_ERRORS: dict[str, tuple[int, str]] = {
    "video_too_large": (413, "The file is over 100 MB"),
    "unsupported_video": (
        415,
        "Send an MP4, MOV or WebM file with H.264, H.265, VP8, VP9 or AV1 video",
    ),
    "bad_video": (422, "The video is damaged, incomplete or has no usable frames"),
    "bad_video_dimensions": (422, "The picture must be from 64x64 to 1920x1080 pixels"),
    "video_too_long": (422, "The video is longer than 5 minutes"),
    "upload_timeout": (408, "The upload took too long"),
}


def install_error_handlers(app: FastAPI) -> None:
    async def domain(_: Request, error: Exception) -> JSONResponse:
        return problem(*DOMAIN_ERRORS[type(error)])

    for kind in DOMAIN_ERRORS:
        app.add_exception_handler(kind, domain)

    @app.exception_handler(ImageError)
    async def image(_: Request, error: ImageError) -> JSONResponse:
        status, detail = IMAGE_ERRORS[error.code]
        return problem(status, error.code, detail)

    @app.exception_handler(VideoError)
    async def video(_: Request, error: VideoError) -> JSONResponse:
        status, detail = VIDEO_ERRORS[error.code]
        return problem(status, error.code, detail)

    @app.exception_handler(HTTPException)
    async def http(_: Request, error: HTTPException) -> JSONResponse:
        code = HTTPStatus(error.status_code).name.lower()
        return problem(error.status_code, code, str(error.detail))

    @app.exception_handler(RequestValidationError)
    async def validation(_: Request, error: RequestValidationError) -> JSONResponse:
        fields = ", ".join(".".join(str(p) for p in e["loc"]) for e in error.errors())
        return problem(422, "invalid_request", f"Check these fields: {fields}")
