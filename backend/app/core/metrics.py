"""Numbers for operators, in the Prometheus text format.

Labels are fixed sets such as route patterns and close codes. Never a session, vehicle or address.
"""

from collections.abc import Callable

from prometheus_client import (
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    ProcessCollector,
    generate_latest,
)

MS = (5, 10, 20, 30, 40, 50, 75, 100, 150, 200, 300, 500, 1000, 2000, 5000)
SECONDS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 30, 120, 600)


class Metrics:
    """One per application, so that tests do not share totals."""

    def __init__(self) -> None:
        r = self.registry = CollectorRegistry()
        ProcessCollector(registry=r)  # memory, processor time, open files. Linux only
        self.requests = Counter(
            "roadlens_http_requests", "HTTP requests", ["method", "route", "status"], registry=r
        )
        self.request_seconds = Histogram(
            "roadlens_http_request_seconds",
            "Time to answer an HTTP request, including receiving its body",
            ["route"],
            buckets=SECONDS,
            registry=r,
        )
        self.inference_ms = Histogram(
            "roadlens_inference_ms", "Model time for one frame", buckets=MS, registry=r
        )
        self.frame_ms = Histogram(
            "roadlens_live_frame_ms",
            "Live frames, from arrival to result. Its count per second is the analysed FPS",
            buckets=MS,
            registry=r,
        )
        self.dropped = Counter(
            "roadlens_live_frames_dropped", "Live frames not analysed", ["reason"], registry=r
        )
        self.closed = Counter(
            "roadlens_live_connections_closed", "Closed live connections", ["code"], registry=r
        )
        self.videos = Counter("roadlens_videos_finished", "Uploaded videos", ["status"], registry=r)
        self.refused = Counter(
            "roadlens_refused", "Visitors turned away by a limit", ["limit"], registry=r
        )
        self.errors = Counter(
            "roadlens_unexpected_errors", "Errors that should not happen", ["part"], registry=r
        )

    def gauge(self, name: str, about: str, read: Callable[[], float]) -> None:
        Gauge(f"roadlens_{name}", about, registry=self.registry).set_function(read)

    def text(self) -> bytes:
        return generate_latest(self.registry)
