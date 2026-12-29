"""Runtime settings, read from ROADLENS_* environment variables."""

import dataclasses
import os
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import quote, urlsplit

from pydantic import (
    Field,
    PrivateAttr,
    SecretStr,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.analytics.congestion import CongestionSettings
from app.core.production import problems
from app.vision.models import BASELINE, RECORDS
from app.vision.types import VehicleClass

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_ROOT.parent
MODELS = BACKEND_ROOT / "models"
PREFIX = "ROADLENS_"


class ConfigurationError(Exception):
    """The settings cannot be used. The text names them, without their values."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix=PREFIX,
        env_file=REPO_ROOT / ".env",
        extra="ignore",
        hide_input_in_errors=True,  # it may hold a password
    )

    _own_file: bool = PrivateAttr(default=False)

    # development: everything is allowed.
    # testing: the rules of production, except that this computer may be reached without HTTPS.
    # production: unsafe settings are refused, and the server does not start.
    environment: Literal["development", "testing", "production"] = "development"

    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True

    # A version from vision/models.json. If it cannot be loaded, the baseline is used instead.
    model: str = BASELINE.version
    # Allows a recorded model whose evaluation did not support using it.
    allow_unapproved_model: bool = False
    # Filled in from the chosen version. Set both to use a file that is not recorded.
    weights_path: Path = Path()
    weights_sha256: str = Field(default="", pattern=r"^([0-9a-f]{64})?$")
    device: Literal["auto", "cpu", "cuda"] = "auto"
    image_size: int = Field(default=640, ge=160, le=1280, multiple_of=32)

    # The model's class name -> vehicle class. Names are checked against the loaded model.
    # Default: the chosen version's own.
    vehicle_classes: dict[str, VehicleClass] = Field(default_factory=dict)

    # POST /api/v1/detections. Only for development, where it is on unless turned off.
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
    # A file with the password, used when the address has none. Fits container secrets.
    database_password_file: Path | None = None
    save_interval_s: float = Field(default=5, ge=0.1, le=10)  # at most this much is lost in a crash
    retention_days: int = Field(default=30, ge=1, le=3650)

    # Browser origins allowed to call the API and open the live stream.
    allowed_origins: list[str] = ["http://localhost:3100", "http://127.0.0.1:3100"]
    # Networks of your own reverse proxy, such as 172.20.0.0/24. Only their word about a visitor's
    # address is believed.
    trusted_proxies: list[str] = []
    max_live_sessions: int = Field(default=2, ge=1, le=64)
    # Open live connections, including those that have not yet shown a token.
    max_live_connections: int = Field(default=32, ge=1, le=1024)
    reconnect_grace_s: float = Field(default=30, ge=0)
    start_timeout_s: float = Field(default=5, gt=0)
    idle_timeout_s: float = Field(default=30, gt=0)
    max_messages_per_s: float = Field(default=60, gt=0)
    # For each visitor, which means each network address.
    workspaces_per_minute: int = Field(default=10, ge=1)
    connections_per_minute: int = Field(default=60, ge=1)
    requests_per_minute: int = Field(default=600, ge=1)
    # Camera sessions, and separately uploads, that one visitor may have open. 0 is no limit.
    max_sessions_per_visitor: int = Field(default=0, ge=0, le=64)
    # A camera session ends after this long, so that others get a turn. 0 is no limit.
    live_time_limit_s: float = Field(default=0, ge=0, le=86400)
    # New work is refused above this share of the container's memory.
    max_memory_share: float = Field(default=0.9, gt=0, le=1)

    # Uploaded videos: how many may be held at once, including the one being analysed.
    max_videos: int = Field(default=3, ge=1, le=16)
    video_time_limit_s: float = Field(default=1200, gt=0, le=3600)
    # Private and emptied at every start, so give each server its own. Default: the system's
    # temporary folder.
    upload_dir: Path | None = None

    # GET /metrics exists only with this, and asks for it as a bearer token.
    metrics_token: SecretStr | None = None

    # What is running, for the source link that the AGPL requires. Built into the image.
    source_url: str = ""
    host_notice: str = Field(default="", max_length=500)
    commit: str = Field(default="", pattern=r"^([0-9a-f]{40})?$")

    @field_validator("congestion", mode="before")
    @classmethod
    def known_names(cls, value: Any) -> Any:
        """A misspelt name would otherwise be ignored in silence."""
        if isinstance(value, dict):
            unknown = value.keys() - {f.name for f in dataclasses.fields(CongestionSettings)}
            if unknown:
                raise ValueError(f"unknown congestion settings: {', '.join(sorted(unknown))}")
        return value

    @model_validator(mode="after")
    def choose_model(self) -> Self:
        given = set(self.model_fields_set)
        self._own_file = bool(given & {"weights_path", "weights_sha256"})
        if self.model not in RECORDS:
            raise ValueError(f"unknown model {self.model}; choose from {', '.join(RECORDS)}")
        record = RECORDS[self.model]
        if not record.approved and not self.allow_unapproved_model:
            raise ValueError(
                f"{self.model} is not approved for use; see its evaluation, or set "
                "ROADLENS_ALLOW_UNAPPROVED_MODEL=true to try it"
            )
        # Setting only one of the two would check a file against another file's checksum.
        if "weights_path" not in given:
            self.weights_path = MODELS / record.file
        if "weights_sha256" not in given:
            self.weights_sha256 = record.sha256
        if "vehicle_classes" not in given:
            self.vehicle_classes = record.classes
        if self.environment != "development":
            if "image_endpoint" not in given:
                self.image_endpoint = False
            known = {PREFIX + name.upper() for name in type(self).model_fields}
            unknown = [n for n in os.environ if n.upper().startswith(PREFIX)]
            found = list(problems(self, sorted(n for n in unknown if n.upper() not in known)))
            if found:
                raise ValueError(f"not safe for {self.environment}:\n  " + "\n  ".join(found))
        return self

    @property
    def connection_url(self) -> str | None:
        """The database address with its password."""
        if self.database_url is None:
            return None
        url = self.database_url.get_secret_value()
        parts = urlsplit(url)
        if self.database_password_file is None or parts.password or not parts.username:
            return url
        try:
            password = self.database_password_file.read_text().strip()
        except OSError as error:
            raise ValueError("ROADLENS_DATABASE_PASSWORD_FILE cannot be read") from error
        user, _, rest = parts.netloc.rpartition("@")
        return parts._replace(netloc=f"{user}:{quote(password, safe='')}@{rest}").geturl()

    @property
    def recorded_model(self) -> str | None:
        """The version that should be running, or None when a file of the owner's own is used."""
        return None if self._own_file else self.model

    def baseline(self) -> Self | None:
        """The same settings with the pretrained model. None if another try makes no sense."""
        if self.recorded_model in (None, BASELINE.version):
            return None
        return self.model_copy(
            update={
                "model": BASELINE.version,
                "weights_path": MODELS / BASELINE.file,
                "weights_sha256": BASELINE.sha256,
                "vehicle_classes": BASELINE.classes,
            }
        )

    @property
    def upload_folder(self) -> Path:
        return self.upload_dir or Path(tempfile.gettempdir()) / f"roadlens-uploads-{self.port}"


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as error:
        lines = [
            ": ".join([*(PREFIX + str(part).upper() for part in e["loc"][:1]), e["msg"]])
            for e in error.errors(include_url=False, include_input=False, include_context=False)
        ]
        raise ConfigurationError("\n".join(lines)) from None
