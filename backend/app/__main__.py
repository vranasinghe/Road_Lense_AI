"""Run the server: python -m app."""

import sys

import uvicorn

from app.core.config import ConfigurationError, get_settings
from app.core.logging import configure_logging

SHUTDOWN_S = 10  # for requests in progress. Saving what is left comes after that


def main() -> None:
    try:
        settings = get_settings()
    except ConfigurationError as error:
        sys.exit(f"RoadLens did not start. {error}")
    configure_logging(settings.log_level, settings.log_json)
    uvicorn.run(
        "app.api:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        workers=1,  # live session state is in this process
        # Both are needed to keep client addresses out of the logs: WebSocket connections are
        # reported at INFO even without the access log. The app writes its own events.
        access_log=False,
        log_level="warning",
        log_config=None,  # app.core.logging formats everything
        proxy_headers=bool(settings.trusted_proxies),
        forwarded_allow_ips=settings.trusted_proxies,
        server_header=False,
        timeout_graceful_shutdown=SHUTDOWN_S,
        ws_max_size=1024 * 1024,  # hard stop; the app rejects smaller oversize frames politely
        ws_max_queue=2,
        ws_per_message_deflate=False,  # JPEG does not compress further
    )


if __name__ == "__main__":
    main()
