"""Uploaded videos: receive, check, queue, analyse in order, and always delete.

One worker analyses one video at a time. It shares the inference thread with live sessions. A file
can wait and a road cannot, so while anyone is live it uses about a quarter of that thread.
"""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from io import BufferedReader
from pathlib import Path
from typing import BinaryIO, Literal, cast
from weakref import WeakKeyDictionary

import numpy as np
import structlog

from app.services.processor import FrameProcessor, ProcessedFrame
from app.services.registry import (
    ACTIVE,
    ServerFullError,
    Session,
    SessionRegistry,
    SessionStatus,
    Source,
    VisitorLimitError,
    Workspace,
)
from app.vision.interface import Frame
from app.vision.video_decoder import END, FRAME, HEADER, TOO_LONG

MAX_VIDEO_BYTES = 100 * 1024 * 1024
CONTENT_TYPES = {"video/mp4": "mp4", "video/quicktime": "mp4", "video/webm": "webm"}
UPLOAD_TIMEOUT_S = 600
STALL_TIMEOUT_S = 20  # without any new data
DECODE_TIMEOUT_S = 20  # for one frame, or to open the file
MAX_FILE_AGE_S = 3600
SWEEP_EVERY_S = 600
WRITE_BYTES = 1024 * 1024
LIVE_PAUSE = 3  # times the length of one inference, after each frame, while anyone is live

log = structlog.get_logger()

Stage = Literal["uploading", "waiting", "running", "finished"]


class VideoError(Exception):
    """The video cannot be used. The code is safe to show."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class VideoStateError(Exception):
    """The session is not in a state that allows this."""


@dataclass(frozen=True, slots=True)
class VideoInfo:
    width: int
    height: int
    analysed_width: int
    analysed_height: int
    source_fps: float | None
    duration_ms: float | None  # the file's own claim, for progress only


class VideoReader:
    """Frames from the decoder process. Reading blocks, so call it from a worker thread."""

    def __init__(self, path: Path, max_fps: int) -> None:
        # The decoder needs no settings, so it gets none.
        environment = {k: v for k, v in os.environ.items() if not k.startswith("ROADLENS_")}
        python = sys.executable
        if sys.platform == "win32":
            # In a virtual environment python.exe is a launcher. Stopping it would leave the real
            # decoder running with the file open. The multiprocessing module does the same.
            python = getattr(sys, "_base_executable", python)
            environment["__PYVENV_LAUNCHER__"] = sys.executable
        self._process = subprocess.Popen(  # noqa: S603  (no shell; the path is one we made)
            [python, "-m", "app.vision.video_decoder", str(path), str(max_fps)],
            cwd=Path(__file__).resolve().parents[2],
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,  # decoder messages contain the file's path
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self._output = cast(BufferedReader, self._process.stdout)
        self._shape = (0, 0, 3)
        self.decoded_frames = 0

    def open(self) -> VideoInfo:
        try:
            described = json.loads(self._output.readline(4096))
        except ValueError as error:  # it crashed or was stopped
            raise VideoError("bad_video") from error
        if "error" in described:
            raise VideoError(described["error"])
        info = VideoInfo(**described)
        self._shape = (info.analysed_height, info.analysed_width, 3)
        return info

    def read(self) -> tuple[Frame, float] | None:
        """The next frame and its time in the video. None at the end.

        Call open() first.
        """
        header = self._output.read(HEADER.size)
        if len(header) < HEADER.size:
            raise VideoError("bad_video")
        code, time_ms, self.decoded_frames = HEADER.unpack(header)
        if code == END:
            return None
        if code != FRAME:
            raise VideoError("video_too_long" if code == TOO_LONG else "bad_video")
        frame = np.empty(self._shape, np.uint8)
        if self._output.readinto(frame.data.cast("B")) < frame.nbytes:
            raise VideoError("bad_video")
        return frame, time_ms

    def kill(self) -> None:
        """Stop at once. A thread blocked in read() then sees the end of the output."""
        self._process.kill()
        self._process.wait()

    def close(self) -> None:
        self.kill()
        self._output.close()


@dataclass(eq=False)
class VideoJob:
    session: Session
    path: Path
    token_hash: bytes = b""
    stage: Stage = "uploading"
    received_bytes: int = 0
    info: VideoInfo | None = None
    position_ms: float = 0.0
    decoded_frames: int = 0
    reason: str | None = None  # why it failed
    ended_early: bool = False  # the file stopped well before its stated length
    latest: tuple[float, ProcessedFrame] | None = None
    created: float = field(default_factory=time.monotonic)
    reader: VideoReader | None = None

    @property
    def active(self) -> bool:
        return self.session.status in ACTIVE

    def stop(self) -> None:
        """Called whenever the session finishes, for any reason."""
        self.stage = "finished"
        self.latest = None  # holds temporary vehicle IDs
        if self.reader is not None:
            self.reader.kill()
        self.delete_file()

    def delete_file(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except PermissionError:
            pass  # Windows: still open here. Whoever has it open deletes it next.


class VideoService:
    def __init__(
        self,
        registry: SessionRegistry,
        folder: Path,
        max_videos: int,
        time_limit_s: float,
        max_per_visitor: int = 0,
    ) -> None:
        self._registry = registry
        self._folder = folder
        self._max_videos = max_videos
        self._time_limit_s = time_limit_s
        self._max_per_visitor = max_per_visitor  # 0 is no limit
        self.on_finished: Callable[[SessionStatus], None] = lambda _: None
        self._jobs: WeakKeyDictionary[Session, VideoJob] = WeakKeyDictionary()
        self._queue: asyncio.Queue[VideoJob] = asyncio.Queue()
        self._swept = time.monotonic()

    # Requests

    @property
    def active_count(self) -> int:
        return sum(job.active for job in self._jobs.values())

    def check_room(self, workspace: Workspace, visitor: str = "") -> None:
        active = [job for job in self._jobs.values() if job.active]
        if (
            self._registry.memory_full
            or len(active) >= self._max_videos
            or any(job.session.workspace_id == workspace.id for job in active)
        ):
            raise ServerFullError
        theirs = sum(job.session.visitor == visitor for job in active)
        if self._max_per_visitor and theirs >= self._max_per_visitor:
            raise VisitorLimitError

    def reserve(self, workspace: Workspace, session: Session, visitor: str = "") -> VideoJob:
        """Take a place before any data is stored, which bounds the disk space used."""
        if session.source is not Source.UPLOAD or session.status is not SessionStatus.CREATED:
            raise VideoStateError
        self.check_room(workspace, visitor)
        session.visitor = visitor
        self._folder.mkdir(parents=True, exist_ok=True)
        # The name is ours alone. The client's file name is never sent or used.
        handle, name = tempfile.mkstemp(prefix="video-", dir=self._folder)
        os.close(handle)
        job = VideoJob(session, Path(name), workspace.token_hash)
        self._jobs[session] = job
        session.status = SessionStatus.QUEUED
        session.disconnect = job.stop
        return job

    async def receive(self, job: VideoJob, chunks: AsyncIterator[bytes], container: str) -> None:
        """Store and check the file, then queue it. On any failure the session has ended."""
        try:
            with job.path.open("wb") as file:
                await self._store(job, chunks, file)
            if not job.active:
                raise VideoStateError
            check_container(job.path, container)
            job.reader = VideoReader(job.path, job.session.max_fps)
            try:
                async with asyncio.timeout(DECODE_TIMEOUT_S):
                    job.info = await asyncio.to_thread(job.reader.open)
                    if await asyncio.to_thread(job.reader.read) is None:
                        raise VideoError("bad_video")
            except TimeoutError as error:
                raise VideoError("bad_video") from error
            finally:
                job.reader.close()
                job.reader = None
            if not job.active:
                raise VideoStateError
        except VideoError as error:
            if not job.active:  # stopping it is what broke the reader
                raise VideoStateError from error
            self._fail(job, error.code)
            raise
        except BaseException:
            self._registry.finish(job.session, SessionStatus.CANCELLED)
            raise
        finally:
            if not job.active:
                job.delete_file()
        job.stage = "waiting"
        self._queue.put_nowait(job)

    async def _store(self, job: VideoJob, chunks: AsyncIterator[bytes], file: BinaryIO) -> None:
        buffer = bytearray()
        try:
            async with asyncio.timeout(UPLOAD_TIMEOUT_S):
                while True:
                    async with asyncio.timeout(STALL_TIMEOUT_S):
                        chunk = await anext(chunks, None)
                    if chunk is None or not job.active:
                        break
                    job.received_bytes += len(chunk)
                    if job.received_bytes > MAX_VIDEO_BYTES:
                        raise VideoError("video_too_large")
                    buffer += chunk
                    if len(buffer) >= WRITE_BYTES:
                        await asyncio.to_thread(file.write, bytes(buffer))
                        buffer.clear()
        except TimeoutError as error:
            raise VideoError("upload_timeout") from error
        file.write(buffer)

    def get(self, session: Session) -> VideoJob:
        job = self._jobs.get(session)
        if job is None:
            raise VideoStateError
        return job

    def cancel(self, session: Session) -> VideoJob:
        job = self.get(session)
        if not job.active:
            raise VideoStateError
        self._registry.finish(session, SessionStatus.CANCELLED)
        return job

    def queue_position(self, job: VideoJob) -> int | None:
        """How many videos are ahead, or None once it is not waiting."""
        if job.stage != "waiting":
            return None
        return sum(
            other.active and other.stage in ("waiting", "running") and other.created < job.created
            for other in self._jobs.values()
        )

    # Worker

    async def run(self, processor: FrameProcessor) -> None:
        while True:
            job = await self._queue.get()
            if job.active:
                await self._analyse(job, processor)

    async def _analyse(self, job: VideoJob, processor: FrameProcessor) -> None:
        session = job.session
        started = time.perf_counter()
        self._registry.begin(session, job.token_hash)
        job.stage = "running"
        try:
            job.reader = VideoReader(job.path, session.max_fps)
            async with asyncio.timeout(self._time_limit_s):
                await asyncio.to_thread(job.reader.open)
                while (item := await self._next(job.reader)) is not None:
                    frame, time_ms = item
                    if session.tracker is None:  # cancelled
                        return
                    result = await processor.process_frame(
                        frame, time_ms, session.tracker, session.image_size, session.camera
                    )
                    if not job.active:
                        return
                    session.record(time_ms, result)
                    job.decoded_frames = job.reader.decoded_frames
                    job.position_ms, job.latest = time_ms, (time_ms, result)
                    if processor.live_now:
                        await asyncio.sleep(LIVE_PAUSE * result.inference_ms / 1e3)
            job.decoded_frames = job.reader.decoded_frames
            stated = job.info.duration_ms if job.info else None
            if stated is not None:
                missing = stated - job.position_ms
                job.ended_early = missing > max(2000, 0.1 * stated)
            self._registry.finish(session, SessionStatus.COMPLETED)
        except VideoError as error:
            if job.active:  # otherwise the reader was stopped on purpose
                self._fail(job, error.code)
        except TimeoutError:
            self._fail(job, "analysis_timeout")
        except asyncio.CancelledError:
            self._registry.finish(session, SessionStatus.INTERRUPTED)
            raise
        except Exception:
            log.exception("video_failed", session_id=session.id)
            self._fail(job, "analysis_failed")
        finally:
            if job.reader is not None:
                job.reader.close()
                job.reader = None
            job.delete_file()
            self.on_finished(session.status)
            log.info(
                "video_finished",
                session_id=session.id,
                status=session.status,
                reason=job.reason,
                analysed_frames=session.processed_frames,
                crossings=session.analytics.total,
                seconds=round(time.perf_counter() - started, 1),
            )

    @staticmethod
    async def _next(reader: VideoReader) -> tuple[Frame, float] | None:
        try:
            async with asyncio.timeout(DECODE_TIMEOUT_S):
                return await asyncio.to_thread(reader.read)
        except TimeoutError as error:
            reader.kill()  # frees the thread
            raise VideoError("bad_video") from error

    def _fail(self, job: VideoJob, code: str) -> None:
        job.reason = code
        self._registry.finish(job.session, SessionStatus.FAILED)

    # Files

    def clear(self) -> None:
        """At start and stop nothing is in use, so nothing may remain, even after a crash."""
        for path in self._folder.glob("video-*"):
            try:
                path.unlink(missing_ok=True)
            except PermissionError:
                log.warning("video_file_in_use")  # the next start removes it

    def sweep(self) -> None:
        """A second safeguard: remove anything old that no active video owns."""
        now = time.monotonic()
        if now - self._swept < SWEEP_EVERY_S:
            return
        self._swept = now
        owned = {job.path for job in self._jobs.values() if job.active}
        for path in self._folder.glob("video-*"):
            if path not in owned and time.time() - path.stat().st_mtime > MAX_FILE_AGE_S:
                path.unlink(missing_ok=True)


def check_container(path: Path, container: str) -> None:
    """Look at the content itself. The declared type is only a claim."""
    with path.open("rb") as file:
        start = file.read(64)
    is_mp4 = start[4:8] == b"ftyp"
    is_webm = start.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in start
    if not (is_mp4 if container == "mp4" else is_webm):
        raise VideoError("unsupported_video")
