"""SENTINEL FastAPI application."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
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


@app.api_route("/", methods=["GET", "HEAD"], response_class=HTMLResponse, include_in_schema=False)
def root():
    """Human-friendly landing page for anyone who opens the API's base URL."""
    from html import escape

    from app.database import SessionLocal
    from app.models import OnboardingSession

    try:
        with SessionLocal() as db:
            sessions = db.query(OnboardingSession).count()
        db_line = f"Database online &middot; {sessions} onboarding sessions loaded"
    except Exception:  # noqa: BLE001
        db_line = "Database unavailable"
    ui = escape(settings.frontend_url)
    ui_link = (f'<a class="btn primary" href="{ui}">Open the SENTINEL dashboard &rarr;</a>' if ui else "")
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>SENTINEL API</title>
<style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b1120;color:#e2e8f0;
font:16px/1.5 Inter,system-ui,-apple-system,Segoe UI,sans-serif}}
main{{max-width:640px;padding:40px 24px}}h1{{margin:0 0 4px;font-size:30px;letter-spacing:.08em}}
.ok{{display:inline-flex;gap:8px;align-items:center;color:#34d399;font-weight:600}}
.dot{{width:10px;height:10px;border-radius:50%;background:#34d399}}p{{color:#94a3b8}}
.links{{display:flex;flex-wrap:wrap;gap:10px;margin:24px 0}}
.btn{{padding:10px 16px;border-radius:10px;border:1px solid #2a3a5c;color:#e2e8f0;text-decoration:none}}
.btn:hover{{background:#17223b}}.primary{{background:#2563eb;border-color:#2563eb;color:#fff}}
code{{color:#cbd5e1}}small{{color:#64748b}}
</style></head><body><main>
<h1>SENTINEL API</h1>
<div class="ok"><span class="dot"></span>Service is running</div>
<p>Backend for SENTINEL, an agentic deepfake &amp; synthetic-identity defence platform for digital onboarding.
This address serves the REST API; the user interface is the dashboard.</p>
<p>{db_line}</p>
<div class="links">{ui_link}
<a class="btn" href="/docs">Interactive API docs</a>
<a class="btn" href="/api/health">Health check</a>
<a class="btn" href="/api/system/status">Agents &amp; capabilities</a></div>
<small>Hackathon prototype &middot; synthetic data only &middot; not connected to any government ID system.</small>
</main></body></html>"""


app.include_router(onboarding.router)
app.include_router(review.router)
app.include_router(misc.router)
