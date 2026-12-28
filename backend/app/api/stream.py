"""Live WebSocket: one frame processed at a time, at most one waiting, newest wins."""

import asyncio
import time
from typing import Literal

import structlog
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError

from app.api.schemas import (
    CLIENT_MESSAGE,
    ConfigErrorMessage,
    ConfigureMessage,
    CountingMessage,
    CountingState,
    CountingUpdate,
    EndedMessage,
    FrameErrorMessage,
    ReadyMessage,
    ResetMessage,
    ResultMessage,
    StartMessage,
    StopMessage,
    VehicleOut,
)
from app.core.config import Settings
from app.services.frames import (
    MAX_JPEG_BYTES,
    MAX_SIDE,
    FrameError,
    FramePacket,
    ProtocolError,
    parse_packet,
)
from app.services.processor import FrameProcessor, normalise_box
from app.services.registry import (
    ServerFullError,
    Session,
    SessionFinishedError,
    SessionNotFoundError,
    SessionRegistry,
    SessionStatus,
    UnauthorizedError,
)

router = APIRouter()
log = structlog.get_logger()

MAX_TEXT = 8192
SEND_TIMEOUT_S = 10
MAX_CONSECUTIVE_FAILURES = 5


class RateLimiter:
    """Token bucket holding one second of messages."""

    def __init__(self, per_second: float) -> None:
        self._rate = self._tokens = per_second
        self._last = time.monotonic()

    def allow(self) -> bool:
        now = time.monotonic()
        self._tokens = min(self._rate, self._tokens + (now - self._last) * self._rate)
        self._last = now
        if self._tokens < 1:
            return False
        self._tokens -= 1
        return True


class LiveConnection:
    def __init__(
        self, socket: WebSocket, session: Session, processor: FrameProcessor, settings: Settings
    ) -> None:
        self._socket = socket
        self._session = session
        self._processor = processor
        self._settings = settings
        self._waiting: tuple[FramePacket, float] | None = None
        self._frame_ready = asyncio.Event()
        self._closed_by_server = asyncio.Event()
        self._send_lock = asyncio.Lock()
        self._limiter = RateLimiter(settings.max_messages_per_s)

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
        while True:
            try:
                async with asyncio.timeout(self._settings.idle_timeout_s):
                    message = await self._socket.receive()
            except TimeoutError as error:
                raise ProtocolError(4408, "idle") from error
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code") or 1006)
            if not self._limiter.allow():
                raise ProtocolError(4400, "too many messages")
            text = message.get("text")
            if text is not None:
                if await self._handle(text):
                    return
                continue
            try:
                await self._accept(parse_packet(message.get("bytes") or b""))
            except FrameError as error:
                await self._reject(error.sequence, error.code)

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
        if isinstance(message, ConfigureMessage):
            session.start_counting(message.to_setup())
        else:
            session.start_counting()
        await self.send(CountingMessage(session_id=session.id, counting=CountingState.of(session)))
        return False

    async def _accept(self, packet: FramePacket) -> None:
        session = self._session
        if (
            packet.sequence <= session.last_sequence
            or packet.captured_ms <= session.last_captured_ms
        ):
            raise FrameError(packet.sequence, "out_of_order")
        session.last_sequence = packet.sequence
        session.last_captured_ms = packet.captured_ms
        replaced, self._waiting = self._waiting, (packet, time.perf_counter())
        self._frame_ready.set()
        if replaced is not None:
            session.dropped_frames += 1
            await self._reject(replaced[0].sequence, "superseded")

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
                await self._reject(error.sequence, error.code)
            except (WebSocketDisconnect, TimeoutError):
                raise
            except Exception:
                failures += 1
                log.exception("inference_failed", session_id=self._session.id)
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    raise
                await self._reject(packet.sequence, "inference_failed")

    async def _process(self, packet: FramePacket, received: float) -> None:
        session = self._session
        if session.tracker is None:  # the session ended while this frame was waiting
            return
        result = await self._processor.process(packet, session.tracker, session.image_size)
        crossings = session.record(packet.captured_ms, result)
        vehicles = []
        for vehicle in result.vehicles:
            box = normalise_box(vehicle.detection.box, result.width, result.height)
            if box is not None:
                vehicles.append(
                    VehicleOut(
                        id=vehicle.track_id,
                        vehicle_class=vehicle.detection.vehicle_class,
                        confidence=round(vehicle.detection.confidence, 4),
                        box=box,
                        in_region=vehicle.track_id in session.inside,
                    )
                )
        await self.send(
            ResultMessage(
                session_id=session.id,
                sequence=packet.sequence,
                captured_ms=packet.captured_ms,
                inference_ms=round(result.inference_ms, 2),
                processing_ms=round((time.perf_counter() - received) * 1e3, 2),
                visible=session.visible,
                in_region=len(session.inside),
                vehicles=vehicles,
                duration_ms=round(session.duration_ms),
                counting=CountingUpdate.of(session, crossings),
            )
        )

    async def _reject(self, sequence: int, code: str) -> None:
        await self.send(
            FrameErrorMessage(session_id=self._session.id, sequence=sequence, code=code)
        )


class InvalidSetupError(Exception):
    """A readable "configure" message with an unusable setup. The connection stays open."""

    def __init__(self, detail: str, code: Literal["invalid_lines", "invalid_regions"]) -> None:
        super().__init__(detail)
        self.code = code


def parse_control(text: str) -> StopMessage | ConfigureMessage | ResetMessage:
    if len(text) > MAX_TEXT:
        raise ProtocolError(4413, "message too large")
    try:
        return CLIENT_MESSAGE.validate_json(text)
    except ValidationError as error:
        problems = error.errors(include_url=False, include_context=False, include_input=False)
        location = problems[0]["loc"]
        if location[:2] in (("configure",), ("configure", "lines"), ("configure", "regions")):
            field = ".".join(str(part) for part in location[1:]) or "lines"
            raise InvalidSetupError(
                f"{field}: {problems[0]['msg']}",
                "invalid_regions" if field.startswith("regions") else "invalid_lines",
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
        raise ProtocolError(4400, "bad start message") from error


@router.websocket("/api/v1/sessions/{session_id}/stream")
async def stream(socket: WebSocket, session_id: str) -> None:
    settings: Settings = socket.app.state.settings
    registry: SessionRegistry = socket.app.state.registry
    # Browsers always send Origin. Tools without it still need a valid token.
    origin = socket.headers.get("origin")
    if origin is not None and origin not in settings.allowed_origins:
        await socket.close(4403)  # before accept, so the browser sees HTTP 403
        return
    await socket.accept()

    close_code, reason = 1000, ""
    session: Session | None = None
    connection: LiveConnection | None = None
    try:
        start = await read_start(socket, settings.start_timeout_s)
        processor: FrameProcessor | None = socket.app.state.processor
        if processor is None:
            raise ProtocolError(1011, "model unavailable")
        workspace = registry.authenticate(start.token)
        session = registry.get(workspace, session_id)
        connection = LiveConnection(socket, session, processor, settings)
        resumed = registry.attach(workspace, session_id, connection.disconnect)
        log.info("stream_connected", session_id=session.id, resumed=resumed)
        await connection.send(
            ReadyMessage(
                session_id=session.id,
                resumed=resumed,
                model_version=processor.details.version,
                next_sequence=session.last_sequence + 1,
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
        log.exception("stream_failed", session_id=session_id)
        close_code, reason = 1011, "server error"
    finally:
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
