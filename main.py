import logging
import sqlite3
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.auth import AuthError, require_admin, require_client
from app.db import get_conn, init_db, reset_db
from app.flags import (
    FlagError,
    archive_flag,
    create_flag,
    delete_override,
    evaluate_for_user,
    get_changes,
    get_flag_detail,
    health_info,
    list_flags,
    list_users,
    set_override,
    update_flag,
)
from app.models import ArchiveFlagRequest, CreateFlagRequest, OverrideRequest, UpdateFlagRequest

logger = logging.getLogger("flagpole")
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="FlagPole Feature Flag Service", version="1.0", lifespan=lifespan)


def _db_dep():
    conn = get_conn()
    try:
        yield conn
    finally:
        conn.close()


@app.exception_handler(FlagError)
async def handle_flag_error(_req: Request, exc: FlagError):
    body = {"error": exc.error, "detail": exc.detail}
    body.update(exc.extra)
    return JSONResponse(status_code=exc.status_code, content=body)


@app.exception_handler(AuthError)
async def handle_auth_error(_req: Request, exc: AuthError):
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": exc.error, "detail": exc.detail},
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_req: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    loc = ".".join(str(x) for x in first.get("loc", []))
    msg = first.get("msg", "Invalid request body.")
    detail = f"{loc}: {msg}" if loc else msg
    code = "bad_since" if "since" in loc else "validation_error"
    return JSONResponse(status_code=400, content={"error": code, "detail": detail})


@app.exception_handler(sqlite3.Error)
async def handle_sqlite_error(_req: Request, exc: sqlite3.Error):
    logger.exception("SQLite error: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"error": "database_unavailable", "detail": "database unavailable"},
    )


@app.get("/", include_in_schema=False)
def root_redirect():
    return RedirectResponse(url="/board.html")


@app.get("/health")
def health(conn: sqlite3.Connection = Depends(_db_dep)):
    return health_info(conn)


@app.get("/api/users")
def api_users(
    _actor: str = Depends(require_client),
    conn: sqlite3.Connection = Depends(_db_dep),
):
    return list_users(conn)


@app.get("/api/flags")
def api_list_flags(
    include_archived: bool = Query(default=False),
    _actor: str = Depends(require_client),
    conn: sqlite3.Connection = Depends(_db_dep),
):
    return list_flags(conn, include_archived=include_archived)


@app.get("/api/flags/{key}")
def api_get_flag(
    key: str,
    _actor: str = Depends(require_client),
    conn: sqlite3.Connection = Depends(_db_dep),
):
    return get_flag_detail(conn, key)


@app.post("/api/flags", status_code=201)
def api_create_flag(
    body: CreateFlagRequest,
    actor: str = Depends(require_admin),
    conn: sqlite3.Connection = Depends(_db_dep),
):
    return create_flag(conn, body.key, body.description, actor=actor)


@app.patch("/api/flags/{key}")
def api_update_flag(
    key: str,
    body: UpdateFlagRequest,
    actor: str = Depends(require_admin),
    conn: sqlite3.Connection = Depends(_db_dep),
):
    return update_flag(
        conn,
        key=key,
        rev=body.rev,
        enabled=body.enabled,
        rollout_pct=body.rollout_pct,
        note=body.note,
        actor=actor,
    )


@app.post("/api/flags/{key}/archive")
def api_archive_flag(
    key: str,
    body: Optional[ArchiveFlagRequest] = None,
    actor: str = Depends(require_admin),
    conn: sqlite3.Connection = Depends(_db_dep),
):
    note = body.note if body else ""
    return archive_flag(conn, key=key, note=note, actor=actor)


@app.put("/api/flags/{key}/overrides/{user}")
def api_set_override(
    key: str,
    user: str,
    body: OverrideRequest,
    actor: str = Depends(require_admin),
    conn: sqlite3.Connection = Depends(_db_dep),
):
    return set_override(conn, key=key, user_id=user, value=body.value, actor=actor)


@app.delete("/api/flags/{key}/overrides/{user}")
def api_delete_override(
    key: str,
    user: str,
    actor: str = Depends(require_admin),
    conn: sqlite3.Connection = Depends(_db_dep),
):
    return delete_override(conn, key=key, user_id=user, actor=actor)


@app.get("/api/evaluate")
def api_evaluate(
    user: str = Query(..., min_length=1),
    _actor: str = Depends(require_client),
    conn: sqlite3.Connection = Depends(_db_dep),
):
    return evaluate_for_user(conn, user)


@app.get("/api/changes")
def api_changes(
    since: int = Query(default=0),
    limit: int = Query(default=500),
    flag_key: Optional[str] = Query(default=None),
    _actor: str = Depends(require_client),
    conn: sqlite3.Connection = Depends(_db_dep),
):
    return get_changes(conn, since=since, limit=limit, flag_key=flag_key)


@app.post("/api/admin/reset")
def api_admin_reset(_actor: str = Depends(require_admin)):
    head = reset_db()
    return {"reset": True, "head": head}


app.mount("/", StaticFiles(directory=str(STATIC_DIR)), name="static")
