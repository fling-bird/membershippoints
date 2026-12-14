from __future__ import annotations
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.admin.common import account_dict
from app.api.dependencies import require_permission
from app.database import get_db
from app.domain import utcnow
from app.membership import MAX_PREPAID_MONTHS, extend_account, start_renewal
from app.models import AdminUser, AuditLog, PlatformSettings
from app.operations import platform_settings

admin_router = APIRouter()
DB = Annotated[Session, Depends(get_db)]
FIELDS = ("signin_enabled", "signin_rate_bps", "signin_min_points", "signin_max_points",
          "renewal_enabled", "renewal_fee_points", "renewal_free_days")


class MembershipSettings(BaseModel):
    signin_enabled: bool
    signin_rate_bps: int = Field(ge=1, le=10_000)
    signin_min_points: int = Field(ge=0, le=1_000_000)
    signin_max_points: int = Field(ge=1, le=1_000_000)
    renewal_enabled: bool
    renewal_fee_points: int = Field(ge=0, le=100_000_000)
    renewal_free_days: int = Field(ge=1, le=366)

    @model_validator(mode="after")
    def check_range(self):
        if self.signin_min_points > self.signin_max_points:
            raise ValueError("签到保底积分不能大于封顶积分")
        return self


class AccountExtend(BaseModel):
    days: int = Field(ge=1, le=366)
    reason: str = Field(min_length=2, max_length=500)


def settings_dict(item: PlatformSettings) -> dict:
    return {key: getattr(item, key) for key in FIELDS} | {"max_prepaid_months": MAX_PREPAID_MONTHS}


@admin_router.get("/membership-settings")
def get_settings(_: Annotated[AdminUser, Depends(require_permission("rule:read"))], db: DB):
    item = platform_settings(db)
    db.commit()
    return settings_dict(item)


@admin_router.put("/membership-settings")
def update_settings(body: MembershipSettings, admin: Annotated[AdminUser, Depends(require_permission("rule:write"))], db: DB):
    platform_settings(db)
    item = db.scalar(select(PlatformSettings).where(PlatformSettings.id == 1).with_for_update().execution_options(populate_existing=True))
    before = settings_dict(item)
    for key, value in body.model_dump().items():
        setattr(item, key, value)
    started = start_renewal(db, utcnow()) if body.renewal_enabled and not before["renewal_enabled"] else 0
    db.add(AuditLog(actor_type="ADMIN", actor_id=admin.id, action="MEMBERSHIP_SETTINGS_UPDATED", target_type="platform_settings",
                    target_id="1", details=jsonable_encoder({"before": before, "after": body.model_dump(), "accounts_started": started})))
    db.commit()
    return settings_dict(item) | {"accounts_started": started}


@admin_router.post("/accounts/{account_id}/extend")
def extend(account_id: int, body: AccountExtend, admin: Annotated[AdminUser, Depends(require_permission("account:write"))], db: DB):
    account = extend_account(db, account_id, body.days, body.reason.strip(), admin.id)
    db.commit()
    return account_dict(account)
