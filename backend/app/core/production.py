"""Settings that a public server must refuse. docs/CONFIGURATION.md explains each one."""

import ipaddress
from collections.abc import Iterator
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from app.vision.models import RECORDS

if TYPE_CHECKING:
    from app.core.config import Settings

MIN_PASSWORD = 16
LOCAL = ("localhost", "127.0.0.1", "[::1]")


def problems(settings: "Settings", unknown: list[str]) -> Iterator[str]:
    """Every reason not to start. Never repeats a value that could be secret."""
    production = settings.environment == "production"

    # Models. Approval is recorded with the model, so no variable can grant it.
    if not RECORDS[settings.model].approved:
        yield f"ROADLENS_MODEL: {settings.model} has not passed its evaluation"
    if settings.allow_unapproved_model:
        yield "ROADLENS_ALLOW_UNAPPROVED_MODEL: only for development"
    if settings.recorded_model is None:
        yield "ROADLENS_WEIGHTS_PATH and ROADLENS_WEIGHTS_SHA256: only for development"
    known = RECORDS[settings.model].classes
    if any(known.get(name) != kind for name, kind in settings.vehicle_classes.items()):
        yield "ROADLENS_VEHICLE_CLASSES: may leave classes out, but not rename them"

    if settings.image_endpoint:
        yield "ROADLENS_IMAGE_ENDPOINT: only for development"
    if not settings.log_json:
        yield "ROADLENS_LOG_JSON: must be true"
    if settings.log_level == "DEBUG":
        yield "ROADLENS_LOG_LEVEL: DEBUG is only for development"

    if not settings.allowed_origins:
        yield "ROADLENS_ALLOWED_ORIGINS: name the address of the website"
    for origin in settings.allowed_origins:
        parts = urlsplit(origin)
        host = f"[{parts.hostname}]" if parts.hostname and ":" in parts.hostname else parts.hostname
        if not host or "*" in origin or origin != f"{parts.scheme}://{parts.netloc}".lower():
            yield "ROADLENS_ALLOWED_ORIGINS: each must be exact, such as https://example.org"
        elif parts.scheme != "https" and (production or host not in LOCAL):
            yield "ROADLENS_ALLOWED_ORIGINS: must use https"

    for proxy in settings.trusted_proxies:
        try:
            if ipaddress.ip_network(proxy).prefixlen == 0:
                raise ValueError
        except ValueError:
            yield "ROADLENS_TRUSTED_PROXIES: name the addresses or networks of your own proxy"

    if settings.database_url is not None:
        password = urlsplit(settings.connection_url or "").password or ""
        if len(password) < MIN_PASSWORD:
            yield f"ROADLENS_DATABASE_URL: needs a password of {MIN_PASSWORD} characters or more"
    token = settings.metrics_token
    if token is not None and len(token.get_secret_value()) < MIN_PASSWORD:
        yield f"ROADLENS_METRICS_TOKEN: needs {MIN_PASSWORD} characters or more"

    if settings.live_time_limit_s == 0:
        yield "ROADLENS_LIVE_TIME_LIMIT_S: a public server needs a limit"
    if settings.max_sessions_per_visitor == 0:
        yield "ROADLENS_MAX_SESSIONS_PER_VISITOR: a public server needs a limit"

    # AGPL-3.0 section 13: visitors must be able to get the source of what is running.
    if production and not settings.commit:
        yield "ROADLENS_COMMIT: the full commit ID that this server was built from"
    if production and not settings.source_url.startswith("https://"):
        yield "ROADLENS_SOURCE_URL: the public repository, required by the AGPL"

    # Visitors must be told who keeps their network address, which RoadLens cannot know by itself.
    if production and not settings.host_notice.strip():
        yield "ROADLENS_HOST_NOTICE: who runs the server, where, and how long they keep their logs"

    for name in unknown:
        yield f"{name}: unknown setting"
