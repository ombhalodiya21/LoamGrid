# Copyright 2026 Om Bhalodiya. Licensed under the Apache License, Version 2.0.

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from loamgrid_core.provenance import ErrorDetail, ErrorEnvelope

HTTP_STATUS_TO_CODE: dict[int, str] = {
    400: "invalid_geometry",
    401: "unauthenticated",
    403: "insufficient_scope",
    404: "not_found",
    409: "duplicate_or_state_conflict",
    422: "invalid_input",
    429: "rate_limited",
    503: "provider_unavailable",
}


class AppError(Exception):
    """Domain or infrastructure error mapped to canonical ErrorEnvelope responses."""

    def __init__(
        self,
        *,
        status_code: int,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or {}
        self.headers = headers or {}
        self.extra_headers = extra_headers or []


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


def _error_response(
    *,
    status_code: int,
    code: str,
    message: str,
    request_id: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    extra_headers: list[tuple[str, str]] | None = None,
) -> JSONResponse:
    envelope = ErrorEnvelope(
        error=ErrorDetail(
            code=code,
            message=message,
            request_id=request_id,
            details=details or {},
        )
    )
    response = JSONResponse(
        status_code=status_code,
        content=envelope.model_dump(mode="json"),
        headers=headers or None,
    )
    if extra_headers:
        for header_name, header_value in extra_headers:
            response.headers.append(header_name, header_value)
    return response


def register_exception_handlers(app: FastAPI) -> None:
    """Attach global exception handlers returning canonical ErrorEnvelope payloads."""

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(
            status_code=exc.status_code,
            code=exc.code,
            message=exc.message,
            request_id=_request_id(request),
            details=exc.details,
            headers=exc.headers,
            extra_headers=exc.extra_headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        sanitized_errors = [
            {
                "loc": [str(part) for part in err.get("loc", [])],
                "msg": str(err.get("msg", "Invalid input")),
                "type": str(err.get("type", "value_error")),
            }
            for err in exc.errors()
        ]
        return _error_response(
            status_code=422,
            code="invalid_input",
            message="Request payload failed schema validation.",
            request_id=_request_id(request),
            details={"validation_errors": sanitized_errors},
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        code = HTTP_STATUS_TO_CODE.get(exc.status_code, "invalid_input")
        message = str(exc.detail) if exc.detail else "Request could not be completed."
        return _error_response(
            status_code=exc.status_code,
            code=code,
            message=message,
            request_id=_request_id(request),
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, _exc: Exception) -> JSONResponse:
        return _error_response(
            status_code=500,
            code="internal_error",
            message="An unexpected internal error occurred.",
            request_id=_request_id(request),
        )
