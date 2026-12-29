"""Live WebSocket: one frame processed at a time, at most one waiting, newest wins."""

import asyncio
import time
from typing import Literal

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError

from app.api.guard import VisitorLimiter
from app.api.http import find_workspace, get_visitor
from app.api.schemas import (
    CLIENT_MESSAGE,
    PROTOCOL_VERSION,
    AlertsMessage,
    ConfigErrorMessage,
    ConfigureMessage,
    ControlMessage,
    CountingMessage,
    CountingState,
    CountingUpdate,
    EndedMessage,
    FrameErrorMessage,
    PingMessage,
    PongMessage,
    ReadyMessage,
    ResultMessage,
    StartMessage,
    StopMessage,
    vehicles_out,
)
from app.core.config import Settings
from app.core.metrics import Metrics
from app.services.frames import (
    MAX_JPEG_BYTES,
    MAX_SIDE,
    FrameError,
    FramePacket,
    ProtocolError,
    parse_packet,
)
from app.services.processor import FrameProcessor
from app.services.recorder import HistoryUnavailableError
from app.services.registry import (
    ServerFullError,
    Session,
    SessionFinishedError,
    SessionNotFoundError,
    SessionRegistry,
    SessionStatus,
    Source,
    UnauthorizedError,
    VisitorLimitError,
)

router = APIRouter()
log = structlog.get_logger()

MAX_TEXT = 8192
SEND_TIMEOUT_S = 10
MAX_CONSECUTIVE_FAILURES = 5
FRAME_BURST_S = 1.0
KNOWN_CODES = {1000, 1001, 1006, 1009, 1011, 1012} | set(range(4400, 4431))
HEARTBEAT_MS = 5000  # how often clients should send "ping"


class RateLimiter:
    """Token bucket, one second deep unless told otherwise."""

    def __init__(self, per_second: float, burst_s: float = 1) -> None:
        self._rate = per_second
        self._size = self._tokens = per_second * burst_s
        self._last = time.monotonic()

    def allow(self) -> bool:
        now = time.monotonic()
        self._tokens = min(self._size, self._tokens + (now - self._last) * self._rate)
        self._last = now
        if self._tokens < 1:
            return False
        self._tokens -= 1
        return True


class LiveConnection:
    def __init__(
        self,
        socket: WebSocket,
        session: Session,
        processor: FrameProcessor,
        settings: Settings,
        metrics: Metrics | None = None,
    ) -> None:
        self._socket = socket
        self._session = session
        self._processor = processor
        self._settings = settings
        self._metrics = metrics or Metrics()
        self._waiting: tuple[FramePacket, float] | None = None
        self._frame_ready = asyncio.Event()
        self._closed_by_server = asyncio.Event()
        self._send_lock = asyncio.Lock()
        self._messages = RateLimiter(settings.max_messages_per_s)
        self._frames = RateLimiter(session.max_fps, FRAME_BURST_S)

    def disconnect(self) -> None:
        """Ask this connection to close: it was replaced, or its session ended."""
        self._closed_by_server.set()

    async def send(self, message: BaseModel) -> None:
        async with asyncio.timeout(SEND_TIMEOUT_S), self._send_lock:
            await self._socket.send_text(message.model_dump_json(by_alias=True))

    async def run(self) -> bool:
        """Serve until the client stops (True) or the server closes the connection (False)."""
        reader = asyncio.create_task(self._read())
        worker = asyncio.create_task(self._work())
        closed = asyncio.create_task(self._closed_by_server.wait())
        tasks = (reader, worker, closed)
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            if worker.done() and isinstance(worker.exception(), WebSocketDisconnect):
                # The client left before its last result. Read on: it may have said "stop" first.
                await asyncio.wait((reader, closed), timeout=1, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        if self._closed_by_server.is_set():
            return False
        if not reader.cancelled():
            reader.result()  # re-raise its failure
            return True
        worker.result()
        return False

    async def _read(self) -> None:
        clock = asyncio.get_running_loop().time
        last_frame = clock()
        while True:
            try:
                # Only frames count. A heartbeat must not hold a place that sends no video.
                async with asyncio.timeout_at(last_frame + self._settings.idle_timeout_s):
                    message = await self._socket.receive()
            except TimeoutError as error:
                raise ProtocolError(4408, "idle") from error
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code") or 1006)
            if not self._messages.allow():
                raise ProtocolError(4400, "too many messages")
            text = message.get("text")
            if text is not None:
                if await self._handle(text):
                    return
                continue
            last_frame = clock()
            try:
                packet = parse_packet(message.get("bytes") or b"")
                if not self._frames.allow():
                    self._session.dropped_frames += 1
                    self._metrics.dropped.labels("rate_limited").inc()
                    raise FrameError(packet.frame_id, "rate_limited")
                await self._accept(packet)
            except FrameError as error:
                await self._reject(error.frame_id, error.code)

    async def _handle(self, text: str) -> bool:
        """Handle a control message. Returns True for "stop"."""
        session = self._session
        try:
            message = parse_control(text)
        except InvalidSetupError as error:
            await self.send(
                ConfigErrorMessage(session_id=session.id, code=error.code, detail=str(error))
            )
            return False
        if isinstance(message, StopMessage):
            session.dropped_frames += message.dropped_frames
            return True
        if isinstance(message, PingMessage):
            await self.send(PongMessage(session_id=session.id, sent_ms=message.sent_ms))
            return False
        if isinstance(message, AlertsMessage):
            session.set_alerts(message.to_settings())
        elif isinstance(message, ConfigureMessage):
            session.start_counting(message.to_setup(), message.to_calibration())
        else:
            session.start_counting()
        await self.send(CountingMessage(session_id=session.id, counting=CountingState.of(session)))
        return False

    async def _accept(self, packet: FramePacket) -> None:
        session = self._session
        if (
            packet.frame_id <= session.last_frame_id
            or packet.captured_ms <= session.last_captured_ms
        ):
            raise FrameError(packet.frame_id, "out_of_order")
        session.last_frame_id = packet.frame_id
        session.last_captured_ms = packet.captured_ms
        replaced, self._waiting = self._waiting, (packet, time.perf_counter())
        self._frame_ready.set()
        if replaced is not None:
            session.dropped_frames += 1
            self._metrics.dropped.labels("superseded").inc()
            await self._reject(replaced[0].frame_id, "superseded")

    async def _work(self) -> None:
        failures = 0
        while True:
            await self._frame_ready.wait()
            self._frame_ready.clear()
            if self._waiting is None:
                continue
            (packet, received), self._waiting = self._waiting, None
            try:
                await self._process(packet, received)
                failures = 0
            except FrameError as error:
                self._session.record_failure(packet.captured_ms)
                await self._reject(error.frame_id, error.code)
            except (WebSocketDisconnect, TimeoutError):
                raise
            except Exception:
                self._session.record_failure(packet.captured_ms)
                failures += 1
                self._metrics.errors.labels("inference").inc()
                log.exception("inference_failed", session_id=self._session.id)
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    raise
                await self._reject(packet.frame_id, "inference_failed")

    async def _process(self, packet: FramePacket, received: float) -> None:
        session = self._session
        if session.tracker is None:  # the session ended while this frame was waiting
            return
        result = await self._processor.process(
            packet, session.tracker, session.image_size, session.camera
        )
        sample = (session.revision, session.traffic.samples)
        crossings = session.record(packet.captured_ms, result)
        sampled = sample != (session.revision, session.traffic.samples)
        processing_ms = (time.perf_counter() - received) * 1e3
        self._metrics.frame_ms.observe(processing_ms)

        await self.send(
            ResultMessage(
                session_id=session.id,
                frame_id=packet.frame_id,
                captured_ms=packet.captured_ms,
                inference_ms=round(result.inference_ms, 2),
                processing_ms=round(processing_ms, 2),
                width=result.width,
                height=result.height,
                visible=session.visible,
                in_region=len(session.inside),
                vehicles=vehicles_out(session, result),
                duration_ms=round(session.duration_ms),
                counting=CountingUpdate.of(session, crossings, sampled),
            )
        )

    async def _reject(self, frame_id: int, code: str) -> None:
        await self.send(
            FrameErrorMessage(session_id=self._session.id, frame_id=frame_id, code=code)
        )


class InvalidSetupError(Exception):
    """A readable "configure" message with an unusable setup. The connection stays open."""

    def __init__(
        self, detail: str, code: Literal["invalid_lines", "invalid_regions", "invalid_speed"]
    ) -> None:
        super().__init__(detail)
        self.code = code


def parse_control(text: str) -> ControlMessage:
    if len(text) > MAX_TEXT:
        raise ProtocolError(4413, "message too large")
    try:
        return CLIENT_MESSAGE.validate_json(text)
    except ValidationError as error:
        problems = error.errors(include_url=False, include_context=False, include_input=False)
        location = problems[0]["loc"]
        if location[:1] == ("configure",) and (
            len(location) == 1 or location[1] in ("lines", "regions", "speed")
        ):
            speed = problems[0]["type"] == "invalid_speed"
            field = ".".join(str(part) for part in location[1:]) or ("speed" if speed else "lines")
            raise InvalidSetupError(
                f"{field}: {problems[0]['msg']}",
                "invalid_speed"
                if field.startswith("speed")
                else "invalid_regions"
                if field.startswith("regions")
                else "invalid_lines",
            ) from error
        raise ProtocolError(4400, "unknown message") from error


async def read_start(socket: WebSocket, timeout_s: float) -> StartMessage:
    try:
        async with asyncio.timeout(timeout_s):
            message = await socket.receive()
    except TimeoutError as error:
        raise ProtocolError(4400, "start message expected") from error
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(message.get("code") or 1006)
    text = message.get("text")
    if text is None or len(text) > MAX_TEXT:
        raise ProtocolError(4400, "start message expected")
    try:
        return StartMessage.model_validate_json(text)
    except ValidationError as error:
        problems = error.errors(include_url=False, include_context=False, include_input=False)
        if any(problem["loc"] == ("version",) for problem in problems):
            raise ProtocolError(4400, f"protocol version {PROTOCOL_VERSION} required") from error
        raise ProtocolError(4400, "bad start message") from error


def admit(socket: WebSocket, limit: int) -> bool:
    """Bound open connections, including those that have not yet shown a valid token."""
    if socket.app.state.live_connections >= limit:
        return False
    socket.app.state.live_connections += 1
    return True


@router.websocket("/api/v1/ws/live/{session_id}")
async def stream(socket: WebSocket, session_id: str) -> None:
    settings: Settings = socket.app.state.settings
    registry: SessionRegistry = socket.app.state.registry
    # Browsers always send Origin. Tools without it still need a valid token.
    origin = socket.headers.get("origin")
    metrics: Metrics = socket.app.state.metrics
    if origin is not None and origin not in settings.allowed_origins:
        metrics.refused.labels("origin").inc()
        await socket.close(4403)  # before accept, so the browser sees HTTP 403
        return
    visitor = get_visitor(socket)
    limiter: VisitorLimiter = socket.app.state.connection_limiter
    await socket.accept()
    if not limiter.allow(visitor) or not admit(socket, settings.max_live_connections):
        metrics.refused.labels("connections").inc()
        await socket.close(4429, "server full")
        return

    close_code, reason = 1000, ""
    session: Session | None = None
    connection: LiveConnection | None = None
    try:
        start = await read_start(socket, settings.start_timeout_s)
        processor: FrameProcessor | None = socket.app.state.processor
        if processor is None:
            raise ProtocolError(1011, "model unavailable")
        workspace = await find_workspace(registry, socket.app.state.recorder, start.token)
        session = registry.get(workspace, session_id)
        if session.source is not Source.CAMERA:
            session = None
            raise SessionNotFoundError
        connection = LiveConnection(socket, session, processor, settings, metrics)
        resumed = registry.attach(workspace, session_id, connection.disconnect, visitor)
        log.info("stream_connected", session_id=session.id, resumed=resumed)
        await connection.send(
            ReadyMessage(
                session_id=session.id,
                resumed=resumed,
                model_version=processor.details.version,
                image_size=session.image_size,
                max_fps=session.max_fps,
                heartbeat_ms=HEARTBEAT_MS,
                next_frame_id=session.last_frame_id + 1,
                min_captured_ms=max(session.last_captured_ms, 0),
                max_width=MAX_SIDE,
                max_bytes=MAX_JPEG_BYTES,
                counting=CountingState.of(session),
            )
        )
        if await connection.run():
            registry.finish(session, SessionStatus.COMPLETED)
            await connection.send(
                EndedMessage(
                    session_id=session.id,
                    status=session.status,
                    duration_ms=round(session.duration_ms),
                    counting=CountingState.of(session),
                )
            )
        elif session.timed_out:
            close_code, reason = 4410, "time limit"
        else:
            close_code, reason = 4409, "replaced or ended"
    except ProtocolError as error:
        close_code, reason = error.close_code, error.reason
    except UnauthorizedError:
        close_code, reason = 4401, "invalid token"
    except SessionNotFoundError:
        close_code, reason = 4404, "no such session"
    except SessionFinishedError:
        close_code, reason = 4409, "session finished"
    except ServerFullError:
        close_code, reason = 4429, "server full"
        metrics.refused.labels("live_sessions").inc()
    except VisitorLimitError:
        close_code, reason = 4430, "one session at a time"
        metrics.refused.labels("visitor").inc()
    except HistoryUnavailableError:
        close_code, reason = 1011, "history unavailable"
    except WebSocketDisconnect as gone:
        close_code = gone.code
        # Browsers send 1001 when a page closes or navigates away. It will not come back, so free
        # the slot now. Lost connections (1006) and dropped sockets keep the reconnect period.
        if (
            close_code == 1001
            and session is not None
            and connection is not None
            and session.disconnect == connection.disconnect
        ):
            registry.finish(session, SessionStatus.COMPLETED)
    except TimeoutError:
        close_code = 1006  # too slow to receive results
    except Exception:
        # The address is whatever the caller typed, so only a real session is named.
        log.exception("stream_failed", session_id=session.id if session else None)
        metrics.errors.labels("stream").inc()
        close_code, reason = 1011, "server error"
    finally:
        socket.app.state.live_connections -= 1
        metrics.closed.labels(str(close_code) if close_code in KNOWN_CODES else "other").inc()
        if session is not None and connection is not None:
            registry.detach(session, connection.disconnect)
            log.info(
                "stream_closed",
                session_id=session.id,
                status=session.status,
                close_code=close_code,
                processed_frames=session.processed_frames,
                dropped_frames=session.dropped_frames,
                crossings=session.analytics.total,
            )
        try:
            async with asyncio.timeout(SEND_TIMEOUT_S):
                await socket.close(1000 if close_code in (1005, 1006) else close_code, reason)
        except (RuntimeError, TimeoutError, WebSocketDisconnect):
            pass  # the peer had already closed
