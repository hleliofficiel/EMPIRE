"""FastAPI entrypoint."""
from __future__ import annotations

import threading

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

from .api import auth, capabilities, cognitive, company, customers, dashboard, finance, opensource, payments, research, telegram
from .config import get_settings
from .db import init_db
from .logging_setup import configure_logging, get_logger
from .services import lifecycle, notifications
from .services.orchestrator import get_orchestrator

configure_logging()
log = get_logger("empire.api")
settings = get_settings()

REQUESTS = Counter("empire_http_requests_total", "HTTP requests", ["path", "method"])

app = FastAPI(
    title="AUTONOMOUS AI EMPIRE",
    version="2.0.0",
    description="Autonomous digital business organization with a human owner.",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Stripe-Signature"],
)

for router in (auth, capabilities, cognitive, company, customers, dashboard, finance, opensource, payments, research, telegram):
    app.include_router(router.router)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path)
    REQUESTS.labels(path=path, method=request.method).inc()
    return response


@app.get("/healthz", tags=["ops"])
def healthz():
    return {"status": "ok", "version": "2.0.0", "autonomous": settings.autonomous_enabled}


@app.get("/readyz", tags=["ops"])
def readyz():
    from sqlalchemy import text

    from .db import get_engine

    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}
    except Exception as exc:
        return JSONResponse(status_code=503, content={"status": "not ready", "error": str(exc)})


@app.get("/metrics", tags=["ops"])
def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.on_event("startup")
def on_startup():
    init_db(settings)
    if not settings.autonomous_enabled:
        log.info("autonomous mode disabled at boot")
        return

    def boot():
        from .db import get_session_factory

        db = get_session_factory(settings)()
        try:
            result = lifecycle.ensure_started(db, settings, notifications.telegram_sender(settings))
            if result:
                get_orchestrator(settings).process_queue(db, limit=settings.max_tasks_per_cycle)
                notifications.deliver_pending(db, notifications.telegram_sender(settings))
                db.commit()
        except Exception as exc:
            log.warning("startup sequence failed", extra={"extra_data": {"error": str(exc)}})
        finally:
            db.close()

    threading.Thread(target=boot, name="startup-sequence", daemon=True).start()
