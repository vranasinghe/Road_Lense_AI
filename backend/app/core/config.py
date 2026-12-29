"""Runtime settings, read from ROADLENS_* environment variables."""

import dataclasses
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.analytics.congestion import CongestionSettings
from app.vision.models import DEFAULT_CLASSES, YOLO26N
from app.vision.types import VehicleClass

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ROADLENS_", env_file=REPO_ROOT / ".env", extra="ignore"
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True

    weights_path: Path = BACKEND_ROOT / "models" / "yolo26n.pt"
    weights_sha256: str = Field(default=YOLO26N.sha256, pattern=r"^[0-9a-f]{64}$")
    device: Literal["auto", "cpu", "cuda"] = "auto"
    image_size: int = Field(default=640, ge=160, le=1280, multiple_of=32)

    # The model's class name -> vehicle class. Names are checked against the loaded model.
    vehicle_classes: dict[str, VehicleClass] = DEFAULT_CLASSES

    # POST /api/v1/detections, for development and tests.
    image_endpoint: bool = True
    image_confidence: float = Field(default=0.25, ge=0.05, le=0.95)

    # How far past a counting line a vehicle must be, in picture heights, to have crossed it.
    # Prevents false counts from box jitter. Not yet tuned on traffic footage.
    counting_dead_band: float = Field(default=0.01, ge=0, le=0.1)

    # Weights, thresholds and timing of the congestion estimate, as JSON. docs/ANALYTICS.md
    # explains each. The defaults are reasoned starting points, not fitted to labelled traffic.
    congestion: CongestionSettings = CongestionSettings()

    # PostgreSQL, such as postgresql://user:password@localhost/roadlens. Without it, everything
    # works except history, and counts last only as long as the session.
    database_url: SecretStr | None = None
    save_interval_s: float = Field(default=5, ge=0.1, le=10)  # at most this much is lost in a crash
    retention_days: int = Field(default=30, ge=1, le=3650)

    # Browser origins allowed to call the API and open the live stream.
    allowed_origins: list[str] = ["http://localhost:3100", "http://127.0.0.1:3100"]
    max_live_sessions: int = Field(default=2, ge=1, le=64)
    # Open live connections, including those that have not yet shown a token.
    max_live_connections: int = Field(default=32, ge=1, le=1024)
    reconnect_grace_s: float = Field(default=30, ge=0)
    start_timeout_s: float = Field(default=5, gt=0)
    idle_timeout_s: float = Field(default=30, gt=0)
    max_messages_per_s: float = Field(default=60, gt=0)
    workspaces_per_minute: int = Field(default=10, ge=1)

    # Uploaded videos: how many may be held at once, including the one being analysed.
    max_videos: int = Field(default=3, ge=1, le=16)
    video_time_limit_s: float = Field(default=1200, gt=0, le=3600)
    # Private and emptied at every start, so give each server its own. Default: the system's
    # temporary folder.
    upload_dir: Path | None = None

    @field_validator("congestion", mode="before")
    @classmethod
    def known_names(cls, value: Any) -> Any:
        """A misspelt name would otherwise be ignored in silence."""
        if isinstance(value, dict):
            unknown = value.keys() - {f.name for f in dataclasses.fields(CongestionSettings)}
            if unknown:
                raise ValueError(f"unknown congestion settings: {', '.join(sorted(unknown))}")
        return value

    @property
    def upload_folder(self) -> Path:
        return self.upload_dir or Path(tempfile.gettempdir()) / f"roadlens-uploads-{self.port}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
