"""Uploaded video: send the file, follow its progress, cancel it."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from starlette.requests import ClientDisconnect

from app.api.http import CurrentWorkspace, Registry, get_visitor
from app.api.schemas import VideoOut
from app.services.videos import (
    CONTENT_TYPES,
    MAX_VIDEO_BYTES,
    VideoError,
    VideoService,
    VideoStateError,
)

router = APIRouter(prefix="/api/v1/sessions/{session_id}")


def get_videos(request: Request) -> VideoService:
    videos: VideoService = request.app.state.videos
    return videos


Videos = Annotated[VideoService, Depends(get_videos)]


@router.post(
    "/video",
    status_code=202,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                kind: {"schema": {"type": "string", "format": "binary"}} for kind in CONTENT_TYPES
            },
        }
    },
)
async def upload(
    session_id: str,
    request: Request,
    registry: Registry,
    workspace: CurrentWorkspace,
    videos: Videos,
) -> VideoOut:
    """Send the video file itself as the body. It is queued once it has been checked."""
    session = registry.get(workspace, session_id)
    if request.app.state.processor is None:
        raise HTTPException(503, "The detection model is not loaded")
    kind = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if kind not in CONTENT_TYPES:
        raise VideoError("unsupported_video")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_VIDEO_BYTES:
        raise VideoError("video_too_large")
    job = videos.reserve(workspace, session, get_visitor(request))
    try:
        await videos.receive(job, aiter(request.stream()), CONTENT_TYPES[kind])
    except ClientDisconnect as error:
        raise VideoStateError from error
    return VideoOut.of(job, videos.queue_position(job))


@router.get("/video")
async def progress(
    session_id: str, registry: Registry, workspace: CurrentWorkspace, videos: Videos
) -> VideoOut:
    job = videos.get(registry.get(workspace, session_id))
    return VideoOut.of(job, videos.queue_position(job))


@router.post("/cancel", status_code=202)
async def cancel(
    session_id: str, registry: Registry, workspace: CurrentWorkspace, videos: Videos
) -> VideoOut:
    """Stops the work and deletes the file before answering. The counts so far are kept."""
    job = videos.cancel(registry.get(workspace, session_id))
    return VideoOut.of(job, None)
