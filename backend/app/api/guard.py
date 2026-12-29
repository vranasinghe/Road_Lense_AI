"""What every HTTP request passes through: limits, safe headers and timing.

Plain ASGI, because Starlette's middleware base class would buffer uploads.
"""

import hashlib
import hmac
import ipaddress
import re
import secrets
import time
from collections import OrderedDict, deque

import structlog
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.problem import problem
from app.core.metrics import Metrics

MAX_BODY = 64 * 1024
# These read their own bodies and stop at their own limits.
LARGE = re.compile(r"/api/v1/(detections|sessions/[^/]+/video)")
UNCOUNTED = ("/health/live", "/health/ready", "/metrics")

HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
}
# Answers are data, never pages. Not for /docs, which exists in development only.
DATA_POLICY = "default-src 'none'; frame-ancestors 'none'"

log = structlog.get_logger()
_KEY = secrets.token_bytes(32)


def visitor(address: str | None) -> str:
    """A name for one network address that is useless outside this process.

    One IPv6 household has a whole /64, so its addresses count as one visitor.
    """
    text = address or "unknown"
    try:
        parsed = ipaddress.ip_address(text)
        if isinstance(parsed, ipaddress.IPv6Address):
            text = str(parsed.ipv4_mapped or ipaddress.ip_network((parsed, 64), strict=False))
    except ValueError:
        pass
    return hmac.new(_KEY, text.encode(), hashlib.sha256).hexdigest()[:32]


class VisitorLimiter:
    """At most so many events a minute for each visitor. Kept in memory only."""

    def __init__(self, per_minute: int) -> None:
        self._limit = per_minute
        self._recent: OrderedDict[str, deque[float]] = OrderedDict()

    def allow(self, name: str) -> bool:
        now = time.monotonic()
        times = self._recent.setdefault(name, deque())
        self._recent.move_to_end(name)
        while times and now - times[0] > 60:
            times.popleft()
        while len(self._recent) > 10_000:
            self._recent.popitem(last=False)
        if len(times) >= self._limit:
            return False
        times.append(now)
        return True


class Guard:
    def __init__(self, app: ASGIApp, metrics: Metrics, per_minute: int) -> None:
        self._app = app
        self._metrics = metrics
        self._limiter = VisitorLimiter(per_minute)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self._app(scope, receive, send)
        started = time.perf_counter()
        status = 500
        path: str = scope["path"]

        async def answer(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                for name, value in HEADERS.items():
                    headers.setdefault(name, value)
                headers.setdefault("Cache-Control", "no-store")
                if not path.startswith("/docs"):
                    headers.setdefault("Content-Security-Policy", DATA_POLICY)
            await send(message)

        try:
            refusal = self._refusal(scope, path)
            if refusal is not None:
                await refusal(scope, receive, answer)
            else:
                await self._app(scope, receive, answer)
        except Exception:
            self._metrics.errors.labels("http").inc()
            raise
        finally:
            route = getattr(scope.get("route"), "path", "other")
            self._metrics.requests.labels(scope["method"], route, str(status)).inc()
            self._metrics.request_seconds.labels(route).observe(time.perf_counter() - started)

    def _refusal(self, scope: Scope, path: str) -> ASGIApp | None:
        if path in UNCOUNTED:
            return None
        client = scope.get("client")
        if not self._limiter.allow(visitor(client[0] if client else None)):
            self._metrics.refused.labels("requests").inc()
            return problem(429, "too_many_requests", "Too many requests. Try again in a minute")
        if LARGE.fullmatch(path):
            return None
        headers = Headers(scope=scope)
        if "transfer-encoding" in headers:
            return problem(411, "length_required", "State the length of the request")
        length = headers.get("content-length", "0")
        if not length.isdigit() or int(length) > MAX_BODY:
            return problem(413, "request_too_large", "The request is over 64 KB")
        return None
