"""ClaimShield Nexus API entry point.

Run locally:  cd backend && uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import json
import logging
import os
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.api.investigator import directory_router, router as investigator_router
from app.api.routes import router
from app.api.reopen import router as reopen_router
from app.api.rules import router as rules_router
from app.services.investigator_auth import ensure_investigator_schema
from app.core.config import settings
from app.database.session import get_sessionmaker, init_engine
from app.models import tables as T
from app.services.analysis import ensure_demo_dataset, run_analysis
from ml.pipeline import _jsonable

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("claimshield")


def _auto_load():
    try:
        with get_sessionmaker()() as db:
            if db.scalars(select(T.AnalysisRun).where(T.AnalysisRun.status == "COMPLETED")).first():
                return
        log.info("AUTO_LOAD_DEMO: running analysis on the synthetic demo dataset")
        run_analysis("demo", user_id="system")
    except Exception:
        log.exception("Automatic demo load failed (the dataset can still be loaded from the UI)")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        ensure_investigator_schema(init_engine())
    except Exception:
        log.exception("Database initialisation failed; API will report degraded health")
    try:
        ensure_demo_dataset()
    except Exception:
        log.exception("Could not prepare demo dataset")
    if os.getenv("AUTO_LOAD_DEMO", "false").lower() in ("1", "true", "yes"):
        threading.Thread(target=_auto_load, daemon=True).start()
    yield


class SafeJSONResponse(JSONResponse):
    """JSON response that converts NaN/inf and numpy scalars to valid JSON (null / native types)."""

    def render(self, content) -> bytes:
        return json.dumps(_jsonable(content), ensure_ascii=False, allow_nan=False, default=str,
                          separators=(",", ":")).encode("utf-8")


app = FastAPI(title="ARGUS API", version="1.0.0", lifespan=lifespan,
              default_response_class=SafeJSONResponse,
              description="FWA detection, network analytics and SIU case prioritisation on synthetic data.")
app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
app.include_router(router)
app.include_router(investigator_router)   # Investigator PWA (separate frontend in investigator/)
app.include_router(directory_router)      # investigator list for the admin assignment dropdown
app.include_router(rules_router)          # built-in rule catalogue + admin custom rules
app.include_router(reopen_router)         # investigator reopen requests for closed cases (admin decisions)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e.get("loc", []) if x not in ("body", "query"))
        msgs.append(f"{loc}: {e.get('msg')}" if loc else str(e.get("msg")))
    return JSONResponse(status_code=422, content={"detail": "; ".join(msgs) or "Invalid request"})


@app.exception_handler(SQLAlchemyError)
async def db_handler(request: Request, exc: SQLAlchemyError):
    log.exception("database error")
    return JSONResponse(status_code=503, content={"detail": "Database unavailable or query failed. Please retry."})


@app.exception_handler(Exception)
async def generic_handler(request: Request, exc: Exception):
    log.exception("unhandled error")
    return JSONResponse(status_code=500, content={"detail": f"Unexpected server error: {type(exc).__name__}"})
