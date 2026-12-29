"""Workspace, session and model endpoints."""

import re
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from starlette.requests import HTTPConnection

from app.api.guard import VisitorLimiter, visitor
from app.api.schemas import (
    MetricsOut,
    ModelInfo,
    SessionCreate,
    SessionList,
    SessionOut,
    WorkspaceCreated,
)
from app.services.processor import FrameProcessor
from app.services.recorder import Recorder
from app.services.registry import (
    ACTIVE,
    SessionNotFoundError,
    SessionRegistry,
    SessionRunningError,
    SessionStatus,
    Source,
    UnauthorizedError,
    Workspace,
    hash_token,
)

router = APIRouter(prefix="/api/v1")
bearer = HTTPBearer(auto_error=False)
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")  # anything else needs no question to the database


def is_uuid(text: str) -> bool:
    try:
        return str(uuid.UUID(text)) == text
    except ValueError:
        return False


def get_visitor(connection: HTTPConnection) -> str:
    return visitor(connection.client.host if connection.client else None)


def get_registry(request: Request) -> SessionRegistry:
    registry: SessionRegistry = request.app.state.registry
    return registry


Registry = Annotated[SessionRegistry, Depends(get_registry)]


def get_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    return credentials.credentials if credentials else ""


Token = Annotated[str, Depends(get_token)]


async def find_workspace(
    registry: SessionRegistry, recorder: Recorder | None, token: str
) -> Workspace:
    """The workspace in memory, or the one that was saved before a restart."""
    try:
        return registry.authenticate(token)
    except UnauthorizedError:
        if recorder is None or not TOKEN.fullmatch(token):
            raise
    token_hash = hash_token(token)
    workspace_id = await recorder.read(recorder.store.find_workspace, token_hash)
    if workspace_id is None:
        raise UnauthorizedError
    return registry.adopt(token_hash, workspace_id)


def get_recorder(request: Request) -> Recorder | None:
    recorder: Recorder | None = request.app.state.recorder
    return recorder


OptionalRecorder = Annotated[Recorder | None, Depends(get_recorder)]


async def get_workspace(registry: Registry, recorder: OptionalRecorder, token: Token) -> Workspace:
    return await find_workspace(registry, recorder, token)


CurrentWorkspace = Annotated[Workspace, Depends(get_workspace)]


@router.get("/model")
async def model(request: Request) -> ModelInfo:
    processor: FrameProcessor | None = request.app.state.processor
    if processor is None:
        raise HTTPException(503, "The detection model is not loaded")
    return ModelInfo.of(processor.details, processor.device)


@router.post("/workspaces", status_code=201)
async def create_workspace(request: Request, registry: Registry) -> WorkspaceCreated:
    limiter: VisitorLimiter = request.app.state.workspace_limiter
    if not limiter.allow(get_visitor(request)):
        request.app.state.metrics.refused.labels("workspaces").inc()
        raise HTTPException(429, "Too many new workspaces. Try again in a minute")
    workspace, token = registry.create_workspace()
    return WorkspaceCreated(id=workspace.id, token=token)


@router.delete("/workspaces/current", status_code=204)
async def delete_workspace(
    registry: Registry, recorder: OptionalRecorder, workspace: CurrentWorkspace, token: Token
) -> None:
    if recorder is not None:
        await recorder.delete_workspace(workspace.id)
    registry.delete_workspace(token)


@router.post("/sessions", status_code=201)
async def create_session(
    body: SessionCreate, request: Request, registry: Registry, workspace: CurrentWorkspace
) -> SessionOut:
    if body.source is Source.UPLOAD:
        # Say so now, not after the visitor has sent a large file.
        request.app.state.videos.check_room(workspace, get_visitor(request))
    session = registry.create_session(
        workspace,
        body.name,
        body.image_size,
        *body.to_setup(),
        body.source,
        body.max_fps,
        body.to_calibration(),
        body.alerts.to_settings(),
    )
    return SessionOut.model_validate(session)


@router.get("/sessions")
async def list_sessions(workspace: CurrentWorkspace) -> SessionList:
    return SessionList(
        sessions=[SessionOut.model_validate(s) for s in reversed(workspace.sessions.values())]
    )


@router.get("/sessions/{session_id}")
async def get_session(
    session_id: str, registry: Registry, workspace: CurrentWorkspace
) -> SessionOut:
    return SessionOut.model_validate(registry.get(workspace, session_id))


@router.get("/sessions/{session_id}/metrics")
async def get_metrics(
    session_id: str, registry: Registry, workspace: CurrentWorkspace
) -> MetricsOut:
    return MetricsOut.of(registry.get(workspace, session_id))


@router.post("/sessions/{session_id}/end", status_code=204)
async def end_session(session_id: str, registry: Registry, workspace: CurrentWorkspace) -> None:
    """End a camera session whose page is closing. Its totals are kept.

    The page also says goodbye on the stream. But if a result arrives just after the browser closed
    that connection, the network drops everything unread, and leaving looks like a lost connection.
    """
    session = registry.get(workspace, session_id)
    if session.source is not Source.CAMERA:
        raise SessionNotFoundError
    registry.finish(session, SessionStatus.COMPLETED)


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(
    session_id: str, registry: Registry, recorder: OptionalRecorder, workspace: CurrentWorkspace
) -> None:
    """Remove it from memory and from the saved history."""
    known = workspace.sessions.get(session_id)
    if known is not None and known.status in ACTIVE:
        raise SessionRunningError
    saved = False
    if recorder is not None and is_uuid(session_id):
        saved = await recorder.delete_session(workspace.id, session_id)
    if session_id in workspace.sessions:
        registry.delete_session(workspace, session_id)
    elif not saved:
        raise SessionNotFoundError
