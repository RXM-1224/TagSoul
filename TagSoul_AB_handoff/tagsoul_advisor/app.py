"""FastAPI application for the TagSoul advisor (steps 1 and 2).

The public contract is the one described in the team hand-off document:

* ``POST /api/advisor/turn`` -- multipart form with a JSON ``payload`` field and
  an optional ``image`` file.
* ``GET  /api/advisor/session/{session_id}`` -- recover the visible state.
* ``GET  /api/advisor/capabilities`` -- catalog/policy/model information.
* ``GET  /api/staff/handoffs`` and ``POST /api/staff/handoffs/{id}/reply`` are
  the small staff console used by the H2 experiments.

A random visitor id is kept in an HttpOnly cookie and every session is bound to
it; asking for somebody else's session therefore returns 404 rather than 403 so
the endpoint does not reveal whether the id exists.
"""
from __future__ import annotations

import base64
import json
import secrets
import sqlite3
import threading
from contextlib import closing
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import APIRouter, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from tagsoul_catalog.api import create_router as create_catalog_router
from tagsoul_catalog.catalog import Catalog, import_catalog

from .config import Settings, ollama_trust_env
from .model import AdvisorModel, OllamaModel
from . import __version__
from .models import StaffReply, TurnPayload
from .service import AdvisorService, ApiError
from .store import Store

COOKIE_NAME = "tagsoul_visitor"
GROUP_HEADER = "x-tagsoul-group"
TEST_TOKEN_HEADER = "x-tagsoul-test-token"
CASE_HEADER = "x-tagsoul-case-id"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
GROUPS = {"human_only", "free_ai", "constrained_ai"}


def _new_visitor() -> str:
    return "v_" + secrets.token_urlsafe(18)


def _read_payload(raw: str | None) -> TurnPayload:
    if raw is None or not raw.strip():
        raise ApiError(400, "invalid_payload", "the multipart field 'payload' is required")
    try:
        document = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ApiError(400, "invalid_payload", f"payload is not valid JSON: {exc.msg}") from exc
    if not isinstance(document, dict):
        raise ApiError(400, "invalid_payload", "payload must be a JSON object")
    try:
        return TurnPayload.model_validate(document)
    except ValidationError as exc:
        raise ApiError(422, "invalid_payload", str(exc)) from exc


def _verify_test_token(request: Request, settings: Settings) -> None:
    supplied = request.headers.get(TEST_TOKEN_HEADER, "")
    if not secrets.compare_digest(supplied.encode(), settings.test_token.encode()):
        raise ApiError(
            403,
            "group_override_forbidden",
            "changing the H2 group requires the test token header",
        )


def _staff_token(request: Request) -> str:
    supplied = request.headers.get("x-tagsoul-staff-token", "")
    if not supplied:
        authorization = request.headers.get("authorization", "")
        if authorization.lower().startswith("bearer "):
            supplied = authorization[7:].strip()
    return supplied


def _require_staff(request: Request, settings: Settings) -> None:
    if not secrets.compare_digest(_staff_token(request).encode(), settings.staff_token.encode()):
        raise ApiError(401, "staff_auth_required", "a valid staff token is required")


def _policy_version(settings: Settings) -> str:
    path = settings.data_dir / "policies.json"
    try:
        return str(json.loads(path.read_text(encoding="utf-8"))["policy_version"])
    except (OSError, KeyError, json.JSONDecodeError, TypeError):
        return "unknown"


def create_app(
    settings: Settings | None = None,
    *,
    model: AdvisorModel | None = None,
    auto_import: bool = True,
) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.validate()
    settings.image_dir.mkdir(parents=True, exist_ok=True)
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    if auto_import and not settings.catalog_db.exists():
        import_catalog(settings.data_dir, settings.catalog_db)

    catalog = Catalog(settings.catalog_db)
    advisor_model = model or OllamaModel(
        base_url=settings.ollama_url,
        model=settings.model,
        extract_timeout_s=settings.extract_timeout_s,
        explain_timeout_s=settings.explain_timeout_s,
    )
    turn_slots = threading.BoundedSemaphore(settings.model_concurrency)
    store = Store(settings.session_db)
    service = AdvisorService(settings, catalog, store, advisor_model)

    app = FastAPI(
        title="TagSoul Advisor",
        version=__version__,
        description=(
            "TagSoul advisor: catalog-grounded recommendation, multi-turn sessions,"
            " H2 groups, image clues and staff handoff."
        ),
    )
    app.state.settings = settings
    app.state.catalog = catalog
    app.state.service = service
    app.state.model = advisor_model

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-TagSoul-Replayed"],
    )

    @app.exception_handler(ApiError)
    async def api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "detail": exc.detail},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"code": "invalid_request", "detail": str(exc)},
        )

    router = APIRouter(prefix="/api/advisor", tags=["advisor"])

    def visitor_for(request: Request, response: Response) -> str:
        visitor = request.cookies.get(COOKIE_NAME)
        if not visitor:
            visitor = _new_visitor()
        response.set_cookie(
            COOKIE_NAME,
            visitor,
            max_age=60 * 60 * 24 * 30,
            httponly=True,
            samesite="lax",
            secure=settings.cookie_secure,
            path="/",
        )
        return visitor

    @router.post("/turn")
    async def turn(
        request: Request,
        response: Response,
        payload: str | None = Form(default=None),
        image: UploadFile | None = File(default=None),
    ) -> dict[str, Any]:
        visitor = visitor_for(request, response)
        group = settings.default_group
        if request.headers.get(GROUP_HEADER):
            _verify_test_token(request, settings)
            group = request.headers[GROUP_HEADER].strip()
            if group not in GROUPS:
                raise ApiError(400, "invalid_group", f"unknown group: {group}")

        parsed = _read_payload(payload)
        image_bytes: bytes | None = None
        warnings: list[str] = []
        if image is not None:
            image_bytes = await image.read(MAX_IMAGE_BYTES + 1)
            if len(image_bytes) > MAX_IMAGE_BYTES:
                raise ApiError(413, "image_too_large", "image must be at most 5 MB")
            content_type = (image.content_type or "").lower()
            if image_bytes and not content_type.startswith("image/"):
                raise ApiError(415, "unsupported_image", "image must be an image/* file")
            if image_bytes and not settings.image_support:
                warnings.append("image_ignored")
                image_bytes = None

        image_b64 = base64.b64encode(image_bytes).decode("ascii") if image_bytes else None
        case_id = request.headers.get(CASE_HEADER) or parsed.case_id
        def handle_turn():
            if not turn_slots.acquire(blocking=False):
                raise ApiError(503, "advisor_busy", "Advisor is busy, please retry this request")
            try:
                return service.turn(visitor, group, parsed, image_bytes, image_b64, case_id=case_id)
            finally:
                turn_slots.release()

        result, replayed = await run_in_threadpool(handle_turn)
        if warnings:
            result["warnings"] = warnings
        response.headers["X-TagSoul-Replayed"] = "true" if replayed else "false"
        response.headers["Cache-Control"] = "no-store"
        return result

    @router.get("/session/{session_id}")
    async def get_session(session_id: str, request: Request, response: Response) -> dict[str, Any]:
        visitor = visitor_for(request, response)
        return await run_in_threadpool(service.snapshot, session_id, visitor)

    @router.get("/capabilities")
    async def capabilities() -> dict[str, Any]:
        return {
            "app_version": __version__,
            "catalog_version": await run_in_threadpool(catalog.version),
            "policy_version": _policy_version(settings),
            "default_group": settings.default_group,
            "groups": sorted(GROUPS),
            "model": settings.model,
            "ranker": service.ranker.name,
            "ranker_config": settings.ranker,
            "image_support": settings.image_support,
            "handoff_enabled": settings.handoff_enabled,
            "group_scope": "session",
            "statuses": ["ok", "clarify", "waiting_human", "retryable_error"],
            "actions": ["message", "switch_mode", "select", "remove", "explore", "reset"],
            "scenes": ["outfit", "room"],
        }

    @router.get("/handoffs")
    async def handoffs(request: Request, status: Literal["pending", "answered"] | None = None):
        _require_staff(request, settings)
        rows = await run_in_threadpool(service.store.list_handoffs, status)
        return {"handoffs": [service.store.handoff_to_dict(row) for row in rows]}

    @router.post("/handoffs/{handoff_id}/reply")
    async def handoff_reply(handoff_id: str, body: StaffReply, request: Request):
        _require_staff(request, settings)
        return await run_in_threadpool(service.staff_reply, handoff_id, body.message, body.staff_alias)

    @router.get("/logs")
    async def logs(
        request: Request,
        case_id: str | None = None,
        group: str | None = None,
        session_id: str | None = None,
        limit: int = 500,
    ):
        supplied = _staff_token(request)
        allowed = secrets.compare_digest(supplied.encode(), settings.staff_token.encode()) or secrets.compare_digest(
            request.headers.get(TEST_TOKEN_HEADER, "").encode(), settings.test_token.encode()
        )
        if not allowed:
            raise ApiError(401, "log_auth_required", "a staff or test token is required")
        records = await run_in_threadpool(
            service.store.list_turn_logs,
            case_id=case_id,
            group=group,
            session_id=session_id,
            limit=limit,
        )
        return {"logs": records, "count": len(records)}

    # The handoff contract is documented under /api/staff; the advisor path
    # stays as a compatibility alias for the step 1-2 dashboard.
    staff_router = APIRouter(prefix="/api/staff", tags=["staff"])

    @staff_router.get("/handoffs")
    async def staff_handoffs(
        request: Request, status: Literal["pending", "answered"] | None = None
    ):
        _require_staff(request, settings)
        rows = await run_in_threadpool(service.store.list_handoffs, status)
        return {"handoffs": [service.store.handoff_to_dict(row) for row in rows]}

    @staff_router.post("/handoffs/{handoff_id}/reply")
    async def staff_handoff_reply(
        handoff_id: str, body: StaffReply, request: Request
    ):
        _require_staff(request, settings)
        return await run_in_threadpool(service.staff_reply, handoff_id, body.message, body.staff_alias)

    app.include_router(router)
    app.include_router(staff_router)
    app.include_router(create_catalog_router(catalog))
    app.mount("/images", StaticFiles(directory=settings.image_dir), name="images")

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["health"])
    def readyz() -> JSONResponse:
        checks = {"catalog": False, "sessions": False, "ollama_model": False}
        try:
            checks["catalog"] = catalog.version() == service.catalog_version and bool(catalog.products())
        except (sqlite3.Error, TypeError, ValueError):
            pass
        try:
            with closing(sqlite3.connect(settings.session_db.resolve().as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
                db.execute("SELECT 1 FROM sessions LIMIT 1")
                checks["sessions"] = True
        except sqlite3.Error:
            pass
        try:
            response = httpx.get(
                f"{settings.ollama_url}/api/tags", timeout=2,
                trust_env=ollama_trust_env(settings.ollama_url),
            )
            response.raise_for_status()
            installed = response.json()["models"]
            names = {row.get("name") or row.get("model") for row in installed}
            checks["ollama_model"] = settings.model in names or f"{settings.model}:latest" in names
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            pass
        ready = all(checks.values())
        return JSONResponse({"status": "ready" if ready else "unavailable", "checks": checks},
                            status_code=200 if ready else 503)

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {"service": "tagsoul-advisor", "docs": "/docs"}

    return app


def build_app() -> FastAPI:
    """Factory for ``uvicorn tagsoul_advisor.app:build_app --factory``."""
    return create_app()


app = create_app()
