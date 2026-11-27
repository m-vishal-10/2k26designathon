"""SENTINEL FastAPI application."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings

settings = get_settings()
logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("sentinel")

from app.api import misc, onboarding, review  # noqa: E402
from app.database import SessionLocal, init_db  # noqa: E402
from app.services.retention import purge_expired  # noqa: E402


@asynccontextmanager
async def lifespan(_: FastAPI):
    version = init_db()
    log.info("Database schema at version %s", version)
    with SessionLocal() as db:
        purge_expired(db)
    yield


app = FastAPI(
    title="SENTINEL API",
    version="1.0.0",
    description="Agentic deepfake & synthetic-identity defence for digital onboarding (hackathon prototype). "
                "All device intelligence and demo identities are synthetic.",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                   allow_origin_regex=settings.cors_origin_regex, allow_credentials=False,
                   allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, exc: StarletteHTTPException):
    return JSONResponse({"error": exc.detail if isinstance(exc.detail, str) else "error", "detail": exc.detail},
                        status_code=exc.status_code, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    errors = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()]
    return JSONResponse({"error": "Validation failed", "detail": errors}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    log.exception("Unhandled error: %s", type(exc).__name__)
    return JSONResponse({"error": "Internal server error"}, status_code=500)


@app.get("/api/health", tags=["system"])
def health():
    return {"status": "ok"}


app.include_router(onboarding.router)
app.include_router(review.router)
app.include_router(misc.router)
