"""Stable, non-sensitive API error responses."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


@dataclass
class SafeAPIError(Exception):
    status_code: int
    code: str
    detail: str


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


def error_payload(request: Request, code: str, detail: str) -> dict[str, str]:
    return {"code": code, "detail": detail, "request_id": _request_id(request)}


def safe_error_response(request: Request, status_code: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content=error_payload(request, code, detail))


async def handle_safe_error(request: Request, exc: SafeAPIError) -> JSONResponse:
    return safe_error_response(request, exc.status_code, exc.code, exc.detail)


async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return safe_error_response(request, 422, "input_invalid", "Invalid request payload.")


async def handle_http_error(request: Request, exc: HTTPException) -> JSONResponse:
    code = {409: "approval_required", 422: "input_invalid", 503: "model_unavailable"}.get(exc.status_code, "request_failed")
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
    if exc.status_code == 422:
        detail = "Invalid request payload."
    if len(detail) > 300 or any(marker in detail.lower() for marker in ("token=", "api_key", "secret", "password", "traceback")):
        detail = "Request failed."
    return safe_error_response(request, exc.status_code, code, detail)


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    return safe_error_response(request, 500, "internal_error", "Forge could not complete the request.")
