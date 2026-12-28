"""Public API and stream message shapes. See docs/API_CONTRACT.md."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from roadlens.sessions.registry import SessionStatus
from roadlens.vision.types import VehicleClass


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorkspaceCreated(BaseModel):
    id: str
    token: str


class SessionCreate(Request):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] = (
        "Live session"
    )
    source: Literal["camera"] = "camera"
    image_size: Literal[320, 480, 640] = 640


class SessionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    source: Literal["camera"] = "camera"
    image_size: int
    status: SessionStatus
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    processed_frames: int
    dropped_frames: int


class SessionList(BaseModel):
    sessions: list[SessionOut]


class ModelInfo(BaseModel):
    name: str
    sha256: str
    device: str
    classes: list[VehicleClass]
    evaluation: None = Field(description="Null until measured on labelled traffic footage")


class StartMessage(Request):
    type: Literal["start"]
    version: Literal[1]
    token: Annotated[str, StringConstraints(max_length=200)]


class StopMessage(Request):
    type: Literal["stop"]
    dropped_frames: int = Field(default=0, ge=0, le=10**9)


class ReadyMessage(BaseModel):
    type: Literal["ready"] = "ready"
    session_id: str
    resumed: bool
    next_sequence: int
    min_captured_ms: float
    max_width: int
    max_bytes: int


class VehicleOut(BaseModel):
    id: int
    vehicle_class: VehicleClass = Field(serialization_alias="class")
    confidence: float
    box: tuple[float, float, float, float]


class ResultMessage(BaseModel):
    type: Literal["result"] = "result"
    session_id: str
    sequence: int
    captured_ms: float
    inference_ms: float
    processing_ms: float
    vehicles: list[VehicleOut]


class FrameErrorMessage(BaseModel):
    type: Literal["frame_error"] = "frame_error"
    session_id: str
    sequence: int
    code: str


class EndedMessage(BaseModel):
    type: Literal["ended"] = "ended"
    session_id: str
    status: SessionStatus
