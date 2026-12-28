"""Runtime settings, read from ROADLENS_* environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent

# Published by GitHub for ultralytics/assets release v8.4.0.
YOLO26N_URL = "https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n.pt"
YOLO26N_SHA256 = "9b09cc8bf347f0fc8a5f7657480587f25db09b34bf33b0652110fb03a8ad4fef"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ROADLENS_", env_file=REPO_ROOT / ".env", extra="ignore"
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True

    weights_path: Path = BACKEND_ROOT / "models" / "yolo26n.pt"
    weights_sha256: str = Field(default=YOLO26N_SHA256, pattern=r"^[0-9a-f]{64}$")
    device: Literal["auto", "cpu", "cuda"] = "auto"
    image_size: int = Field(default=640, ge=160, le=1280, multiple_of=32)

    # How far past a counting line a vehicle must be, in picture heights, to have crossed it.
    # Prevents false counts from box jitter. Not yet tuned on traffic footage.
    counting_dead_band: float = Field(default=0.01, ge=0, le=0.1)

    # Browser origins allowed to call the API and open the live stream.
    allowed_origins: list[str] = ["http://localhost:3100", "http://127.0.0.1:3100"]
    max_live_sessions: int = Field(default=2, ge=1, le=64)
    reconnect_grace_s: float = Field(default=30, ge=0)
    start_timeout_s: float = Field(default=5, gt=0)
    idle_timeout_s: float = Field(default=30, gt=0)
    max_messages_per_s: float = Field(default=60, gt=0)
    workspaces_per_minute: int = Field(default=10, ge=1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
