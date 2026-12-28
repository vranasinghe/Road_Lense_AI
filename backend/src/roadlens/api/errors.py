"""Errors as application/problem+json. Messages never include internal details."""

from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from roadlens.sessions.registry import (
    ServerFullError,
    SessionNotFoundError,
    SessionRunningError,
    UnauthorizedError,
)


def problem(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(
        {
            "type": "about:blank",
            "title": HTTPStatus(status).phrase,
            "status": status,
            "code": code,
            "detail": detail,
        },
        status_code=status,
        media_type="application/problem+json",
        headers={"WWW-Authenticate": "Bearer"} if status == 401 else None,
    )


DOMAIN_ERRORS: dict[type[Exception], tuple[int, str, str]] = {
    UnauthorizedError: (401, "unauthorized", "A valid workspace token is required"),
    SessionNotFoundError: (404, "session_not_found", "No such session"),
    SessionRunningError: (409, "session_running", "Stop the session before deleting it"),
    ServerFullError: (429, "server_full", "The server is busy. Try again soon"),
}


def install_error_handlers(app: FastAPI) -> None:
    async def domain(_: Request, error: Exception) -> JSONResponse:
        return problem(*DOMAIN_ERRORS[type(error)])

    for kind in DOMAIN_ERRORS:
        app.add_exception_handler(kind, domain)

    @app.exception_handler(HTTPException)
    async def http(_: Request, error: HTTPException) -> JSONResponse:
        code = HTTPStatus(error.status_code).name.lower()
        return problem(error.status_code, code, str(error.detail))

    @app.exception_handler(RequestValidationError)
    async def validation(_: Request, error: RequestValidationError) -> JSONResponse:
        fields = ", ".join(".".join(str(p) for p in e["loc"]) for e in error.errors())
        return problem(422, "invalid_request", f"Check these fields: {fields}")
