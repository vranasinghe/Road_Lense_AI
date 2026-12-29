"""Workspace, session and model endpoints."""

import time
from collections import OrderedDict, deque
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.api.schemas import (
    MetricsOut,
    ModelInfo,
    SessionCreate,
    SessionList,
    SessionOut,
    WorkspaceCreated,
)
from app.services.processor import FrameProcessor
from app.services.registry import SessionRegistry, Source, Workspace

router = APIRouter(prefix="/api/v1")
bearer = HTTPBearer(auto_error=False)


class WorkspaceLimiter:
    """Limit new workspaces per client address. Addresses stay in memory and are never logged."""

    def __init__(self, per_minute: int) -> None:
        self._limit = per_minute
        self._recent: OrderedDict[str, deque[float]] = OrderedDict()

    def allow(self, address: str) -> bool:
        now = time.monotonic()
        times = self._recent.setdefault(address, deque())
        self._recent.move_to_end(address)
        while times and now - times[0] > 60:
            times.popleft()
        while len(self._recent) > 10_000:
            self._recent.popitem(last=False)
        if len(times) >= self._limit:
            return False
        times.append(now)
        return True


def get_registry(request: Request) -> SessionRegistry:
    registry: SessionRegistry = request.app.state.registry
    return registry


Registry = Annotated[SessionRegistry, Depends(get_registry)]


def get_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    return credentials.credentials if credentials else ""


Token = Annotated[str, Depends(get_token)]


async def get_workspace(registry: Registry, token: Token) -> Workspace:
    return registry.authenticate(token)


CurrentWorkspace = Annotated[Workspace, Depends(get_workspace)]


@router.get("/model")
async def model(request: Request) -> ModelInfo:
    processor: FrameProcessor | None = request.app.state.processor
    if processor is None:
        raise HTTPException(503, "The detection model is not loaded")
    return ModelInfo.of(processor.details, processor.device)


@router.post("/workspaces", status_code=201)
async def create_workspace(request: Request, registry: Registry) -> WorkspaceCreated:
    limiter: WorkspaceLimiter = request.app.state.workspace_limiter
    if not limiter.allow(request.client.host if request.client else "unknown"):
        raise HTTPException(429, "Too many new workspaces. Try again in a minute")
    workspace, token = registry.create_workspace()
    return WorkspaceCreated(id=workspace.id, token=token)


@router.delete("/workspaces/current", status_code=204)
async def delete_workspace(registry: Registry, token: Token) -> None:
    registry.delete_workspace(token)


@router.post("/sessions", status_code=201)
async def create_session(
    body: SessionCreate, request: Request, registry: Registry, workspace: CurrentWorkspace
) -> SessionOut:
    if body.source is Source.UPLOAD:
        # Say so now, not after the visitor has sent a large file.
        request.app.state.videos.check_room(workspace)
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


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session_id: str, registry: Registry, workspace: CurrentWorkspace) -> None:
    registry.delete_session(workspace, session_id)
