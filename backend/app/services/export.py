"""History as CSV, safe to open in a spreadsheet."""

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import timedelta
from zoneinfo import ZoneInfo

from app.analytics.congestion import LEVELS
from app.analytics.counting.counter import Direction
from app.repositories.reads import Bucket, StoredSession, bucket_start
from app.vision.types import VehicleClass

SAMPLE_LABEL = "SYNTHETIC SAMPLE, not real traffic"
# Spreadsheets treat text that starts like this as a formula, some of them after spaces, and in
# their full-width forms too.
FORMULA_STARTS = tuple("=+-@\t\r\n＝＋－＠")
COLUMNS = (
    "session_id",
    "session_name",
    "source",
    "data",
    "interval_minutes",
    "start_utc",
    "start_local",
    "timezone",
    "video_position",
    "coverage",
    "observed_seconds",
    "counted_seconds",
    "crossings",
    *(f"crossings_{d}" for d in Direction),
    *(f"crossings_{c}" for c in VehicleClass),
    "average_vehicles_visible",
    "congestion_level",
    "congestion_score",
    *(f"seconds_{level}" for level in LEVELS),
    "quality_flags",
    "model_version",
    "model_sha256",
)


def safe_text(text: str) -> str:
    """Text that no spreadsheet will run. A leading apostrophe marks it as text."""
    start = text.lstrip()
    risky = text.startswith(FORMULA_STARTS) or start.startswith(FORMULA_STARTS)
    return f"'{text}" if risky else text


def to_csv(stored: StoredSession, buckets: Iterable[Bucket], timezone: ZoneInfo) -> str:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for bucket in buckets:
        writer.writerow(_row(stored, bucket, timezone))
    return "\ufeff" + out.getvalue()  # without this mark, Excel misreads other alphabets


def _row(stored: StoredSession, bucket: Bucket, timezone: ZoneInfo) -> Sequence[object]:
    row, model = stored.row, stored.model
    at = bucket_start(bucket) if stored.on_clock else None
    counts = [
        bucket.crossings,
        *(bucket.directions[d] for d in Direction),
        *(bucket.classes[c] for c in VehicleClass),
    ]
    known = bucket.known_ms > 0
    return (
        str(row.id),
        safe_text(row.name),
        row.source,
        SAMPLE_LABEL if row.source == "sample" else "measured",
        bucket.length,
        at.strftime("%Y-%m-%dT%H:%M:%SZ") if at else "",
        at.astimezone(timezone).isoformat() if at else "",
        timezone.key if at else "",
        "" if at else str(timedelta(minutes=bucket.minute)),
        bucket.coverage,
        _seconds(bucket.observed_ms),
        _seconds(bucket.counted_ms),
        # Nothing was counted, which is not the same as counting nothing.
        *(counts if bucket.counted else [""] * len(counts)),
        "" if bucket.average_visible is None else round(bucket.average_visible, 2),
        bucket.level or "",
        "" if bucket.score is None else round(bucket.score, 3),
        *(_seconds(bucket.level_ms[level]) if known else "" for level in LEVELS),
        " ".join(sorted(bucket.flags)),
        model.version if model else "",
        model.weights_sha256 if model else "",
    )


def _seconds(ms: int) -> float:
    return round(ms / 1000, 1)
