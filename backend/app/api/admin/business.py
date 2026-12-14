"""Business hierarchy maintenance; all writes serialize on the business line."""
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.database import get_db
from app.models import AdminUser, AuditLog, BusinessLine, BusinessLeader
from app.api.dependencies import require_permission

admin_router = APIRouter()
DB = Annotated[Session, Depends(get_db)]
Actor = Annotated[AdminUser, Depends(require_permission("admin:write"))]


class NameBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value):
        value = value.strip()
        if not value:
            raise ValueError("名称不能为空")
        return value


class LineCreate(NameBody):
    leader_name: str = Field(min_length=1, max_length=100)

    @field_validator("leader_name")
    @classmethod
    def clean_leader(cls, value):
        return cls.clean_name(value)


class LeaderCreate(NameBody):
    parent_id: int = Field(gt=0)


def lock_line(db, line_id):
    line = db.scalar(select(BusinessLine).where(BusinessLine.id == line_id).with_for_update().execution_options(populate_existing=True))
    if not line:
        raise HTTPException(404, detail="业务线不存在")
    return line


def assignment(db, line_id, leader_id):
    if line_id is None:
        if leader_id is not None:
            raise HTTPException(422, detail="请先选择业务线")
        return
    lock_line(db, line_id)
    if leader_id is not None:
        leader = db.scalar(select(BusinessLeader).where(BusinessLeader.id == leader_id).with_for_update().execution_options(populate_existing=True))
        if not leader or leader.line_id != line_id:
            raise HTTPException(422, detail="负责人不属于所选业务线")


def finish(db, actor, action, target_id, details):
    db.add(AuditLog(actor_type="ADMIN", actor_id=actor.id, action=action,
                    target_type="business_line", target_id=str(target_id), details=details))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail="业务线名称已存在，或数据已变化，请刷新后重试")


@admin_router.get("/business-lines")
def list_lines(_: Actor, db: DB):
    lines = db.scalars(select(BusinessLine).order_by(BusinessLine.id.desc())).all()
    leaders = db.scalars(select(BusinessLeader).order_by(BusinessLeader.id)).all()
    counts = dict(db.execute(select(AdminUser.business_line_id, func.count()).group_by(AdminUser.business_line_id)).all())
    return {"items": [{"id": line.id, "name": line.name, "created_at": line.created_at,
        "user_count": counts.get(line.id, 0),
        "leaders": [{"id": x.id, "name": x.name, "parent_id": x.parent_id, "level": x.level}
                    for x in leaders if x.line_id == line.id]} for line in lines]}


@admin_router.post("/business-lines")
def create_line(body: LineCreate, actor: Actor, db: DB):
    line = BusinessLine(name=body.name)
    db.add(line)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail="业务线名称已存在")
    db.add(BusinessLeader(line_id=line.id, name=body.leader_name, level=1))
    finish(db, actor, "BUSINESS_LINE_CREATED", line.id, body.model_dump())
    return {"id": line.id}


@admin_router.patch("/business-lines/{line_id}")
def rename_line(line_id: int, body: NameBody, actor: Actor, db: DB):
    line = lock_line(db, line_id)
    before = line.name
    line.name = body.name
    finish(db, actor, "BUSINESS_LINE_UPDATED", line.id, {"before": before, "after": body.name})
    return {"id": line.id}


@admin_router.post("/business-lines/{line_id}/leaders")
def add_leader(line_id: int, body: LeaderCreate, actor: Actor, db: DB):
    lock_line(db, line_id)
    parent = db.scalar(select(BusinessLeader).where(BusinessLeader.id == body.parent_id).with_for_update().execution_options(populate_existing=True))
    if not parent or parent.line_id != line_id:
        raise HTTPException(422, detail="上级负责人不属于此业务线")
    if parent.level >= 3:
        raise HTTPException(422, detail="最多支持三级负责人")
    leader = BusinessLeader(line_id=line_id, parent_id=parent.id, level=parent.level + 1, name=body.name)
    db.add(leader); db.flush()
    finish(db, actor, "BUSINESS_LEADER_CREATED", line_id, {"leader_id": leader.id, **body.model_dump()})
    return {"id": leader.id}


@admin_router.patch("/business-lines/{line_id}/leaders/{leader_id}")
def rename_leader(line_id: int, leader_id: int, body: NameBody, actor: Actor, db: DB):
    lock_line(db, line_id)
    leader = db.scalar(select(BusinessLeader).where(BusinessLeader.id == leader_id).with_for_update().execution_options(populate_existing=True))
    if not leader or leader.line_id != line_id:
        raise HTTPException(404, detail="负责人不存在")
    before = leader.name
    leader.name = body.name
    finish(db, actor, "BUSINESS_LEADER_UPDATED", line_id, {"leader_id": leader.id, "before": before, "after": body.name})
    return {"id": leader.id}


@admin_router.delete("/business-lines/{line_id}/leaders/{leader_id}")
def delete_leader(line_id: int, leader_id: int, actor: Actor, db: DB):
    lock_line(db, line_id)
    leader = db.scalar(select(BusinessLeader).where(BusinessLeader.id == leader_id).with_for_update().execution_options(populate_existing=True))
    if not leader or leader.line_id != line_id:
        raise HTTPException(404, detail="负责人不存在")
    if leader.level == 1:
        raise HTTPException(409, detail="业务线必须保留一名一级负责人，可以编辑姓名")
    if db.scalar(select(BusinessLeader.id).where(BusinessLeader.parent_id == leader_id).limit(1)):
        raise HTTPException(409, detail="请先移除该负责人下的三级负责人")
    if db.scalar(select(AdminUser.id).where(AdminUser.business_leader_id == leader_id).with_for_update().limit(1)):
        raise HTTPException(409, detail="该负责人已关联用户，请先修改用户归属")
    name = leader.name
    db.delete(leader)
    finish(db, actor, "BUSINESS_LEADER_DELETED", line_id, {"leader_id": leader_id, "name": name})
    return {"ok": True}


@admin_router.delete("/business-lines/{line_id}")
def delete_line(line_id: int, actor: Actor, db: DB):
    line = lock_line(db, line_id)
    if db.scalar(select(AdminUser.id).where(AdminUser.business_line_id == line_id).with_for_update().limit(1)):
        raise HTTPException(409, detail="业务线已关联用户，请先修改用户归属")
    leaders = db.scalars(select(BusinessLeader).where(BusinessLeader.line_id == line_id).order_by(BusinessLeader.level.desc())).all()
    for leader in leaders:
        db.delete(leader)
        db.flush()
    name = line.name
    db.delete(line)
    finish(db, actor, "BUSINESS_LINE_DELETED", line_id, {"name": name})
    return {"ok": True}
