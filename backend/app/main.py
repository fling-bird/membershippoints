from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.encoders import jsonable_encoder
from redis import Redis
from sqlalchemy import text, inspect, select
from sqlalchemy.exc import IntegrityError

from .api import admin_router, router
from .config import settings, validate_production_settings
from .database import Base, SessionLocal, engine
from .domain import DomainError, ensure_default_plan
from .models import AdminUser, Role, TaskSettings
from .maintenance import complete_due_tasks_once, maintain_cycles_once, replenish_pool_once, monitor_operations_once, reconcile_accounts_once, archive_internal_events_once
from .permissions import ROLE_DEFINITIONS
from .security import hash_password
from .schema import verify_schema


logger = logging.getLogger(__name__)

app = FastAPI(title="会员积分系统 API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.client_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(admin_router)


@app.middleware("http")
async def operational_guards(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith(("/v1", "/admin")) else "no-cache"
    return response


@app.exception_handler(DomainError)
async def domain_error_handler(_: Request, exc: DomainError):
    return JSONResponse(status_code=exc.status_code, content={"detail": {"code": exc.code, "message": exc.message}})


@app.on_event("startup")
def startup():
    validate_production_settings()
    if settings.auto_create_schema and not inspect(engine).get_table_names():
        # Bootstrap only an empty database. Existing schemas belong to Alembic.
        Base.metadata.create_all(engine)
    verify_schema(engine)
    for attempt in range(3):
        with SessionLocal() as db:
            try:
                if settings.auto_create_schema and not db.get(TaskSettings, 1):
                    db.add(TaskSettings(id=1))
                roles = {}
                for code, definition in ROLE_DEFINITIONS.items():
                    role = db.query(Role).filter(Role.code == code).first()
                    if not role:
                        role = Role(code=code, name=definition["name"], permissions=definition["permissions"])
                        db.add(role)
                        db.flush()
                    else:
                        role.name = definition["name"]
                        role.permissions = definition["permissions"]
                    roles[code] = role
                # Serialize first-account bootstrap across API processes. Renaming
                # an existing user must never recreate the configured initial admin.
                db.scalar(select(Role).where(Role.id == roles["SUPER_ADMIN"].id).with_for_update())
                if not db.scalar(select(AdminUser.id).limit(1)):
                    db.add(AdminUser(
                        username=settings.admin_username,
                        password_hash=hash_password(settings.admin_password),
                        role_id=roles["SUPER_ADMIN"].id,
                    ))
                db.commit()
                break
            except IntegrityError:
                db.rollback()
                if attempt == 2:
                    raise


async def _run_maintenance_job(job, interval: int) -> None:
    # Each job has its own loop; slow audits cannot delay replenishment.
    # Await completion before scheduling again to avoid overlapping one job.
    while True:
        try:
            await asyncio.to_thread(job)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Inline maintenance job %s failed", job.__name__)
        await asyncio.sleep(interval)


async def _inline_maintenance_loop() -> None:
    interval = max(1, settings.inline_scheduler_interval_seconds)
    jobs = [
        (replenish_pool_once, interval),
        (complete_due_tasks_once, interval),
        (maintain_cycles_once, 60),
        (monitor_operations_once, 60),
        (reconcile_accounts_once, 60),
        (archive_internal_events_once, interval),
    ]
    tasks = [asyncio.create_task(_run_maintenance_job(job, delay)) for job, delay in jobs]
    try:
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@app.on_event("startup")
async def start_inline_scheduler():
    if settings.inline_scheduler_enabled:
        app.state.inline_scheduler_task = asyncio.create_task(_inline_maintenance_loop())


@app.on_event("shutdown")
async def stop_inline_scheduler():
    task = getattr(app.state, "inline_scheduler_task", None)
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@app.get("/health/live")
def health_live():
    return {"status": "ok"}


@app.get("/health/ready")
def health_ready():
    checks = {"database": False, "redis": None}
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception:
        pass
    if not settings.inline_scheduler_enabled:
        checks['redis'] = False
        try:
            Redis.from_url(settings.redis_url, socket_timeout=1, socket_connect_timeout=1).ping()
            checks['redis'] = True
        except Exception:
            pass
    from .member_services import scheduler_health
    from .operations import platform_settings
    scheduler={}
    if checks["database"]:
        with SessionLocal() as db:
            scheduler=scheduler_health(db,platform_settings(db).scheduler_stale_seconds)
    scheduler_available = bool(scheduler) and all(x["healthy"] for x in scheduler.values())
    queue_available = settings.inline_scheduler_enabled or checks["redis"] is True
    status = 200 if checks["database"] and scheduler_available and queue_available else 503
    return JSONResponse(status_code=status, content={
        "status": "ready" if status == 200 else "degraded",
        "scheduler": jsonable_encoder(scheduler),
        "checks": checks | {
            "task_completion": ("inline" if settings.inline_scheduler_enabled else "celery") if scheduler_available else "stale"
        },
    })


@app.get("/health")
def health():
    return health_live()
