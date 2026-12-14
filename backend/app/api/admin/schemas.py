from __future__ import annotations
from app.models import AccountStatus
from datetime import datetime
from pydantic import BaseModel, Field, model_validator, field_validator
from typing import Literal



class CustomerCreate(BaseModel):
    province: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=6, max_length=30)
    id_number: str = Field(min_length=6, max_length=30)
    account_prefix: str = Field(min_length=2, max_length=12)
    notes: str | None = None
    tags: list[str] = Field(default_factory=list, max_length=10)


class AccountBatchCreate(BaseModel):
    count: int = Field(ge=1, le=1000)
    total_points: int = Field(default=0, ge=0, description="历史字段，不限制发放")
    max_active_tasks: int = Field(default=70, ge=1, le=1000)
    start_at: datetime | None = None
    plan_id: int | None = None


class TaskAttributesUpdate(BaseModel):
    ip_lines: list[str] | None = Field(default=None, max_length=500)
    task_types: list[str] | None = Field(default=None, max_length=500)

    @field_validator("ip_lines", "task_types")
    @classmethod
    def validate_options(cls, values):
        if values is None:
            return None
        cleaned = [value.strip() for value in values]
        if any(not value or len(value) > 100 for value in cleaned):
            raise ValueError("每个选项应为 1–100 个字符")
        return list(dict.fromkeys(cleaned))


class TaskConfigUpdate(TaskAttributesUpdate):
    task_hours: int | None = Field(default=None, ge=1, le=8760)
    task_points: int | None = Field(default=None, gt=0, le=1_000_000_000)
    market_size: int | None = Field(default=None, ge=1, le=1000)
    min_task_hours: int | None = Field(default=None, ge=1, le=8760)
    max_task_hours: int | None = Field(default=None, ge=1, le=8760)
    min_unit_points: int | None = Field(default=None, ge=1, le=1_000_000_000)
    max_unit_points: int | None = Field(default=None, ge=1, le=1_000_000_000)

    @model_validator(mode="after")
    def validate_ranges(self):
        values = (self.min_task_hours, self.max_task_hours, self.min_unit_points, self.max_unit_points)
        if any(value is not None for value in values):
            if any(value is None for value in values):
                raise ValueError("请完整填写任务时长范围和单价范围")
            if self.min_task_hours > self.max_task_hours or self.min_unit_points > self.max_unit_points:
                raise ValueError("范围下限不能大于上限")
            if self.task_hours is not None or self.task_points is not None:
                raise ValueError("范围配置不能与旧固定积分配置混用")
        elif self.task_hours is None or self.task_points is None:
            raise ValueError("请填写任务时长范围和单价范围")
        return self


class AccountPlanUpdate(BaseModel):
    plan_id: int


class RedemptionReview(BaseModel):
    action: Literal["approve", "reject", "complete"]
    note: str | None = None
    reference_no: str | None = Field(default=None, max_length=128)


class CustomerUpdate(BaseModel):
    province: str | None = Field(default=None, max_length=100)
    city: str | None = Field(default=None, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, min_length=6, max_length=30)
    id_number: str | None = Field(default=None, min_length=6, max_length=30)
    account_prefix: str | None = Field(default=None, min_length=2, max_length=12)
    notes: str | None = None
    tags: list[str] | None = Field(default=None, max_length=10)


class AccountBatchAction(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    action: Literal["enable", "disable", "switch_plan", "reset_password"]
    plan_id: int | None = None


class AdjustmentCreate(BaseModel):
    account_id: int
    delta_points: int = Field(ge=-10_000_000, le=10_000_000)
    reason: str = Field(min_length=2, max_length=500)


class AccountStatusUpdate(BaseModel):
    status: AccountStatus


class TaskLimitUpdate(BaseModel):
    max_active_tasks: int = Field(ge=1, le=1000)


class PasswordReset(BaseModel):
    password: str | None = Field(default=None, min_length=10, max_length=128)


class AdminCreate(BaseModel):
    business_line_id: int | None = Field(default=None, gt=0)
    business_leader_id: int | None = Field(default=None, gt=0)
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=10, max_length=128)
    role_code: str


class AdminUpdate(BaseModel):
    business_line_id: int | None = Field(default=None, gt=0)
    business_leader_id: int | None = Field(default=None, gt=0)
    username: str = Field(min_length=3, max_length=64, pattern=r"^\S+$")
    role_code: str
    password: str | None = Field(default=None, min_length=10, max_length=128)


class AdminStatusUpdate(BaseModel):
    is_active: bool


class TaskCancel(BaseModel):
    reason: str = Field(min_length=2, max_length=500)


class PoolConfigUpdate(BaseModel):
    pool_target: int = Field(ge=1, le=100000)
    pool_low: int = Field(ge=0, le=99999)
    pool_batch: int = Field(ge=1, le=5000)
    pool_auto: bool

    @model_validator(mode='after')
    def validate_threshold(self):
        if self.pool_low >= self.pool_target:
            raise ValueError('补货阈值必须小于目标库存')
        return self


class PoolRemove(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=2, max_length=500)


class ExportRecord(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    rows: int = Field(ge=0)
