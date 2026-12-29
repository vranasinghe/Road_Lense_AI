"""Detect vehicles in one image. For development and automated tests, not for video.

The image is held in memory only, for the length of the request.
"""

import asyncio
import time
from typing import Annotated, Literal
from uuid import uuid4

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import AwareDatetime
from starlette.requests import ClientDisconnect

from app.api.http import get_workspace
from app.api.schemas import DetectionOut, DetectionsOut, FrameId, ImageTimes
from app.core.config import Settings
from app.services.processor import FrameProcessor, normalise_box
from app.vision.preprocessing import FORMATS, MAX_IMAGE_BYTES, ImageError, decode_image
from app.vision.types import VehicleClass

UPLOAD_TIMEOUT_S = 10
router = APIRouter(prefix="/api/v1")


class InferenceFailedError(Exception):
    pass


async def read_body(request: Request) -> bytes:
    """Stop reading as soon as the limit is passed, whatever Content-Length says."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_IMAGE_BYTES:
        raise ImageError("image_too_large")
    body = bytearray()
    try:
        async with asyncio.timeout(UPLOAD_TIMEOUT_S):
            async for chunk in request.stream():
                body += chunk
                if len(body) > MAX_IMAGE_BYTES:
                    raise ImageError("image_too_large")
    except TimeoutError as error:
        raise HTTPException(408, "The upload took too long") from error
    except ClientDisconnect as error:
        raise ImageError("bad_image") from error
    return bytes(body)


@router.post(
    "/detections",
    dependencies=[Depends(get_workspace)],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {t: {"schema": {"type": "string", "format": "binary"}} for t in FORMATS},
        }
    },
)
async def detect(
    request: Request,
    frame_id: Annotated[FrameId | None, Query()] = None,
    captured_at: Annotated[AwareDatetime | None, Query()] = None,
    confidence: Annotated[float | None, Query(ge=0.05, le=0.95)] = None,
    classes: Annotated[list[VehicleClass] | None, Query(max_length=len(VehicleClass))] = None,
    image_size: Annotated[Literal["320", "480", "640", "960", "1280"] | None, Query()] = None,
) -> DetectionsOut:
    """Send the image file itself as the body."""
    processor: FrameProcessor | None = request.app.state.processor
    if processor is None:
        raise HTTPException(503, "The detection model is not loaded")
    details = processor.details
    if classes and (missing := set(classes) - {c.vehicle_class for c in details.classes}):
        raise HTTPException(422, f"The model is not set up to detect: {', '.join(sorted(missing))}")
    if request.headers.get("content-type", "").split(";")[0].strip().lower() not in FORMATS:
        raise ImageError("unsupported_image")

    settings: Settings = request.app.state.settings
    size = int(image_size) if image_size else settings.image_size
    threshold = settings.image_confidence if confidence is None else confidence
    slot: asyncio.Lock = request.app.state.image_slot
    if slot.locked():  # one at a time, which bounds memory and keeps live sessions moving
        raise HTTPException(429, "Another image is being processed. Try again")
    async with slot:
        data = await read_body(request)
        started = time.perf_counter()
        frame = await asyncio.to_thread(decode_image, data)
        decoded = time.perf_counter()
        try:
            result = await processor.detect_image(frame, size, threshold, classes or None)
        except Exception as error:
            structlog.get_logger().exception("image_inference_failed")
            raise InferenceFailedError from error
        finished = time.perf_counter()

    height, width = frame.shape[:2]
    frame_id = frame_id or str(uuid4())
    times = result.times
    return DetectionsOut(
        frame_id=frame_id,
        captured_at=captured_at,
        model_version=details.version,
        device=processor.device,
        width=width,
        height=height,
        image_size=size,
        confidence_threshold=threshold,
        times_ms=ImageTimes(
            decode=round((decoded - started) * 1e3, 2),
            preprocess=round(times.preprocess, 2),
            inference=round(times.inference, 2),
            postprocess=round(times.postprocess, 2),
            total=round((finished - started) * 1e3, 2),
        ),
        detections=[
            DetectionOut(
                frame_id=frame_id,
                class_id=d.class_id,
                class_name=d.vehicle_class,
                confidence=round(d.confidence, 4),
                box=box,
                captured_at=captured_at,
                model_version=details.version,
            )
            for d in result.detections
            if d.class_id is not None and (box := normalise_box(d.box, width, height)) is not None
        ],
    )
