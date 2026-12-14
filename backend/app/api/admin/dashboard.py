from __future__ import annotations
from app.api.dependencies import require_permission
from app.database import get_db
from app.domain import stats_overview, stats_trend
from app.models import AdminUser
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import Annotated, Literal

admin_router = APIRouter()

@admin_router.get("/dashboard")
def dashboard(_: Annotated[AdminUser, Depends(require_permission("dashboard:read"))], db: Annotated[Session, Depends(get_db)]):
    return stats_overview(db)


@admin_router.get("/stats/overview")
def stats_overview_endpoint(_: Annotated[AdminUser, Depends(require_permission("dashboard:read"))], db: Annotated[Session, Depends(get_db)]):
    return stats_overview(db)


@admin_router.get("/stats/trend")
def stats_trend_endpoint(
    _: Annotated[AdminUser, Depends(require_permission("dashboard:read"))],
    db: Annotated[Session, Depends(get_db)],
    granularity: Literal["day", "month"] = "day",
    span: int = Query(30, ge=1, le=366),
):
    return stats_trend(db, granularity, span)


@admin_router.get("/stats/forecast")
def stats_forecast_endpoint(
    _: Annotated[AdminUser, Depends(require_permission("dashboard:read"))],
    db: Annotated[Session, Depends(get_db)],
    months: int = Query(12, ge=1, le=36),
):
    raise HTTPException(410, detail="月度额度预测已停用")
