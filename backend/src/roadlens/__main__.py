"""Run the server: python -m roadlens."""

import uvicorn

from roadlens.config import get_settings


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        "roadlens.api:create_app",
        factory=True,
        host=settings.host,
        port=settings.port,
        workers=1,  # live session state is in this process
        # Both are needed to keep client addresses out of the logs: WebSocket connections are
        # reported at INFO even without the access log. The app writes its own events.
        access_log=False,
        log_level="warning",
        ws_max_size=1024 * 1024,  # hard stop; the app rejects smaller oversize frames politely
        ws_max_queue=2,
        ws_per_message_deflate=False,  # JPEG does not compress further
    )


if __name__ == "__main__":
    main()
