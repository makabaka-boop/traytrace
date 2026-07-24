from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_admin
from ..models import (
    Batch,
    BatchNumberRule,
    BatchStatus,
    CleaningLine,
    DishType,
    Standard,
    Team,
    User,
)
from ..schemas import (
    BatchNumberRuleIn,
    BatchNumberRuleOut,
    BatchSuspend,
    CleaningLineIn,
    CleaningLineOut,
    DishTypeIn,
    DishTypeOut,
    Message,
    StandardIn,
    StandardOut,
    TeamIn,
    TeamOut,
    UserCreate,
    UserOut,
)
from ..security import hash_password

router = APIRouter(prefix="/api/admin", tags=["管理员"], dependencies=[Depends(require_admin)])


def _get_or_404(db: Session, model: type, oid: int, name: str) -> Any:
    obj = db.get(model, oid)
    if obj is None:
        raise HTTPException(status_code=404, detail=f"{name} 不存在: id={oid}")
    return obj


def _save(db: Session, obj: Any) -> Any:
    try:
        db.add(obj)
        db.commit()
        db.refresh(obj)
        return obj
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="编码或名称已存在")


# ---------- DishType ----------
@router.get("/dish-types", response_model=list[DishTypeOut], summary="餐盘类型列表")
def list_dish_types(db: Session = Depends(get_db)):
    return list(db.scalars(select(DishType).order_by(DishType.id)))


@router.post("/dish-types", response_model=DishTypeOut, status_code=201, summary="新增餐盘类型")
def create_dish_type(body: DishTypeIn, db: Session = Depends(get_db)):
    return _save(db, DishType(**body.model_dump()))


@router.put("/dish-types/{oid}", response_model=DishTypeOut, summary="修改餐盘类型")
def update_dish_type(oid: int, body: DishTypeIn, db: Session = Depends(get_db)):
    obj = _get_or_404(db, DishType, oid, "餐盘类型")
    for k, v in body.model_dump().items():
        setattr(obj, k, v)
    return _save(db, obj)


@router.delete("/dish-types/{oid}", response_model=Message, summary="删除餐盘类型")
def delete_dish_type(oid: int, db: Session = Depends(get_db)):
    obj = _get_or_404(db, DishType, oid, "餐盘类型")
    db.delete(obj); db.commit()
    return Message(message="deleted")


# ---------- CleaningLine ----------
@router.get("/cleaning-lines", response_model=list[CleaningLineOut], summary="清洗线列表")
def list_lines(db: Session = Depends(get_db)):
    return list(db.scalars(select(CleaningLine).order_by(CleaningLine.id)))


@router.post("/cleaning-lines", response_model=CleaningLineOut, status_code=201, summary="新增清洗线")
def create_line(body: CleaningLineIn, db: Session = Depends(get_db)):
    return _save(db, CleaningLine(**body.model_dump()))


@router.put("/cleaning-lines/{oid}", response_model=CleaningLineOut, summary="修改清洗线")
def update_line(oid: int, body: CleaningLineIn, db: Session = Depends(get_db)):
    obj = _get_or_404(db, CleaningLine, oid, "清洗线")
    for k, v in body.model_dump().items():
        setattr(obj, k, v)
    return _save(db, obj)


@router.delete("/cleaning-lines/{oid}", response_model=Message, summary="删除清洗线")
def delete_line(oid: int, db: Session = Depends(get_db)):
    obj = _get_or_404(db, CleaningLine, oid, "清洗线")
    db.delete(obj); db.commit()
    return Message(message="deleted")


# ---------- Team ----------
@router.get("/teams", response_model=list[TeamOut], summary="责任班组列表")
def list_teams(db: Session = Depends(get_db)):
    return list(db.scalars(select(Team).order_by(Team.id)))


@router.post("/teams", response_model=TeamOut, status_code=201, summary="新增责任班组")
def create_team(body: TeamIn, db: Session = Depends(get_db)):
    return _save(db, Team(**body.model_dump()))


@router.put("/teams/{oid}", response_model=TeamOut, summary="修改责任班组")
def update_team(oid: int, body: TeamIn, db: Session = Depends(get_db)):
    obj = _get_or_404(db, Team, oid, "责任班组")
    for k, v in body.model_dump().items():
        setattr(obj, k, v)
    return _save(db, obj)


@router.delete("/teams/{oid}", response_model=Message, summary="删除责任班组")
def delete_team(oid: int, db: Session = Depends(get_db)):
    obj = _get_or_404(db, Team, oid, "责任班组")
    db.delete(obj); db.commit()
    return Message(message="deleted")


# ---------- BatchNumberRule ----------
@router.get("/batch-rules", response_model=list[BatchNumberRuleOut], summary="批次编号规则列表")
def list_rules(db: Session = Depends(get_db)):
    return list(db.scalars(select(BatchNumberRule).order_by(BatchNumberRule.id)))


@router.post("/batch-rules", response_model=BatchNumberRuleOut, status_code=201, summary="新增批次编号规则")
def create_rule(body: BatchNumberRuleIn, db: Session = Depends(get_db)):
    return _save(db, BatchNumberRule(**body.model_dump()))


@router.put("/batch-rules/{oid}", response_model=BatchNumberRuleOut, summary="修改批次编号规则")
def update_rule(oid: int, body: BatchNumberRuleIn, db: Session = Depends(get_db)):
    obj = _get_or_404(db, BatchNumberRule, oid, "批次编号规则")
    for k, v in body.model_dump().items():
        setattr(obj, k, v)
    return _save(db, obj)


@router.delete("/batch-rules/{oid}", response_model=Message, summary="删除批次编号规则")
def delete_rule(oid: int, db: Session = Depends(get_db)):
    obj = _get_or_404(db, BatchNumberRule, oid, "批次编号规则")
    db.delete(obj); db.commit()
    return Message(message="deleted")


# ---------- Standard ----------
@router.get("/standards", response_model=list[StandardOut], summary="抽检/消毒标准列表")
def list_standards(db: Session = Depends(get_db)):
    return list(db.scalars(select(Standard).order_by(Standard.id)))


@router.post("/standards", response_model=StandardOut, status_code=201, summary="新增标准(消毒时长/破损阈值/洁净度/异常集中/超时)")
def create_standard(body: StandardIn, db: Session = Depends(get_db)):
    return _save(db, Standard(**body.model_dump()))


@router.put("/standards/{oid}", response_model=StandardOut, summary="修改标准")
def update_standard(oid: int, body: StandardIn, db: Session = Depends(get_db)):
    obj = _get_or_404(db, Standard, oid, "标准")
    for k, v in body.model_dump().items():
        setattr(obj, k, v)
    return _save(db, obj)


@router.delete("/standards/{oid}", response_model=Message, summary="删除标准")
def delete_standard(oid: int, db: Session = Depends(get_db)):
    obj = _get_or_404(db, Standard, oid, "标准")
    db.delete(obj); db.commit()
    return Message(message="deleted")


# ---------- Users ----------
@router.get("/users", response_model=list[UserOut], summary="账号列表")
def list_users(db: Session = Depends(get_db)):
    return list(db.scalars(select(User).order_by(User.id)))


@router.post("/users", response_model=UserOut, status_code=201, summary="创建账号(管理员/后厨/抽检员)")
def create_user(body: UserCreate, db: Session = Depends(get_db)):
    exists = db.scalars(select(User).where(User.username == body.username)).first()
    if exists:
        raise HTTPException(status_code=409, detail="用户名已存在")
    u = User(
        username=body.username,
        password_hash=hash_password(body.password),
        role=body.role,
        display_name=body.display_name,
    )
    return _save(db, u)


@router.post("/users/{oid}/toggle-active", response_model=UserOut, summary="启用/停用账号")
def toggle_user(oid: int, db: Session = Depends(get_db)):
    u = _get_or_404(db, User, oid, "账号")
    u.is_active = not u.is_active
    db.commit(); db.refresh(u)
    return u


@router.delete("/users/{oid}", response_model=Message, summary="删除账号")
def delete_user(oid: int, db: Session = Depends(get_db)):
    u = _get_or_404(db, User, oid, "账号")
    db.delete(u); db.commit()
    return Message(message="deleted")


# ---------- Batch suspension ----------
@router.post("/batches/{bid}/suspend", summary="暂停使用某批次", response_model=Message)
def suspend_batch(bid: int, body: BatchSuspend, db: Session = Depends(get_db)):
    b = _get_or_404(db, Batch, bid, "批次")
    if b.status == BatchStatus.suspended:
        raise HTTPException(status_code=400, detail="批次已处于暂停状态")
    b.previous_status = b.status.value
    b.status = BatchStatus.suspended
    b.exception_note = (b.exception_note or "") + f"\n[管理员暂停] {body.reason}"
    db.commit()
    return Message(message="suspended", detail=body.reason)


@router.post("/batches/{bid}/resume", summary="恢复暂停批次至暂停前状态", response_model=Message)
def resume_batch(bid: int, db: Session = Depends(get_db)):
    b = _get_or_404(db, Batch, bid, "批次")
    if b.status != BatchStatus.suspended:
        raise HTTPException(status_code=400, detail="仅暂停状态批次可恢复")
    target = b.previous_status
    if not target:
        if b.inspect_time is not None:
            target = BatchStatus.releasable.value if b.release_decision else BatchStatus.exception_hold.value
        elif b.kitchen_submit_time is not None:
            target = BatchStatus.pending_inspection.value
        elif b.cleaning_start_time is not None:
            target = BatchStatus.cleaning.value
        else:
            target = BatchStatus.pending_cleaning.value
    try:
        b.status = BatchStatus(target)
    except ValueError:
        b.status = BatchStatus.pending_cleaning
    b.previous_status = None
    db.commit()
    return Message(message="resumed", detail=f"恢复至 {b.status.value}")
