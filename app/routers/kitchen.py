from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_kitchen
from ..models import (
    Batch,
    BatchNumberRule,
    BatchStatus,
    CleaningLine,
    DishType,
    Team,
    User,
)
from ..rules import evaluate_after_submit, recompute_status, run_time_based_checks
from ..schemas import (
    BatchCleaningStart,
    BatchCreate,
    BatchGenerateNo,
    BatchGenerateNoOut,
    BatchListOut,
    BatchOut,
    BatchSubmit,
)
from ..serializers import batch_to_dict

router = APIRouter(prefix="/api/kitchen", tags=["后厨人员"], dependencies=[Depends(require_kitchen)])


def _get_batch_or_404(db: Session, bid: int) -> Batch:
    b = db.get(Batch, bid)
    if b is None:
        raise HTTPException(status_code=404, detail=f"批次不存在: id={bid}")
    return b


def _validate_refs(db: Session, *, line_id: int, dish_id: int, team_id: int) -> None:
    if db.get(CleaningLine, line_id) is None:
        raise HTTPException(status_code=400, detail=f"清洗线不存在: id={line_id}")
    if db.get(DishType, dish_id) is None:
        raise HTTPException(status_code=400, detail=f"餐盘类型不存在: id={dish_id}")
    if db.get(Team, team_id) is None:
        raise HTTPException(status_code=400, detail=f"责任班组不存在: id={team_id}")


@router.post("/batches/generate-no", response_model=BatchGenerateNoOut, summary="按规则生成批次编号")
def generate_no(body: BatchGenerateNo, db: Session = Depends(get_db)):
    if body.rule_id:
        rule = db.get(BatchNumberRule, body.rule_id)
        if rule is None or not rule.is_active:
            raise HTTPException(status_code=400, detail=f"批次编号规则不可用: id={body.rule_id}")
    else:
        rule = db.scalars(select(BatchNumberRule).where(BatchNumberRule.is_active.is_(True)).order_by(BatchNumberRule.id)).first()
        if rule is None:
            raise HTTPException(status_code=400, detail="未配置可用的批次编号规则")
    prefix = body.prefix or rule.prefix
    today = datetime.utcnow().strftime(rule.date_format)
    like_pattern = f"{prefix}{today}%"
    count = db.scalars(select(func.count(Batch.id)).where(Batch.batch_no.like(like_pattern))).one()
    seq = str(count + 1).zfill(rule.sequence_padding)
    return BatchGenerateNoOut(batch_no=f"{prefix}{today}{seq}")


@router.post("/batches", response_model=BatchOut, status_code=201, summary="新建批次(建档)")
def create_batch(body: BatchCreate, db: Session = Depends(get_db), user: User = Depends(require_kitchen)):
    _validate_refs(db, line_id=body.cleaning_line_id, dish_id=body.dish_type_id, team_id=body.team_id)
    b = Batch(
        batch_no=body.batch_no,
        cleaning_line_id=body.cleaning_line_id,
        dish_type_id=body.dish_type_id,
        team_id=body.team_id,
        cleaning_start_time=body.cleaning_start_time,
        quantity=body.quantity,
        exception_note=body.exception_note,
        kitchen_user_id=user.id,
        status=BatchStatus.cleaning if body.cleaning_start_time else BatchStatus.pending_cleaning,
    )
    if b.cleaning_start_time:
        b.status = BatchStatus.cleaning
    db.add(b)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"同一清洗线下批次编号已存在: line_id={body.cleaning_line_id}, batch_no={body.batch_no}",
        )
    db.refresh(b)
    run_time_based_checks(db)
    db.commit()
    return batch_to_dict(b)


@router.post("/batches/{bid}/start", response_model=BatchOut, summary="开始清洗(记录清洗开始时间)")
def start_cleaning(bid: int, body: BatchCleaningStart, db: Session = Depends(get_db)):
    b = _get_batch_or_404(db, bid)
    if b.status not in (BatchStatus.pending_cleaning, BatchStatus.cleaning, BatchStatus.exception_hold):
        raise HTTPException(status_code=400, detail=f"当前状态 {b.status.value} 不允许开始清洗")
    b.cleaning_start_time = body.cleaning_start_time or datetime.utcnow()
    b.status = BatchStatus.cleaning
    recompute_status(b)
    db.commit(); db.refresh(b)
    run_time_based_checks(db); db.commit()
    return batch_to_dict(b)


@router.post("/batches/{bid}/submit", response_model=BatchOut, summary="后厨提交清洗/消毒结果")
def submit_batch(bid: int, body: BatchSubmit, db: Session = Depends(get_db), user: User = Depends(require_kitchen)):
    b = _get_batch_or_404(db, bid)
    if b.status not in (BatchStatus.cleaning, BatchStatus.pending_inspection, BatchStatus.exception_hold):
        raise HTTPException(status_code=400, detail=f"当前状态 {b.status.value} 不允许提交")
    if not b.cleaning_start_time:
        raise HTTPException(status_code=400, detail="尚未记录清洗开始时间")
    if body.disinfection_finish_time < b.cleaning_start_time:
        raise HTTPException(status_code=400, detail="消毒完成时间不能早于清洗开始时间")
    if body.broken_count > body.quantity:
        raise HTTPException(status_code=400, detail="破损数量不能超过批次数量")
    b.disinfection_finish_time = body.disinfection_finish_time
    b.quantity = body.quantity
    b.broken_count = body.broken_count
    if body.exception_note:
        b.exception_note = body.exception_note
    b.kitchen_submit_time = body.submit_time or datetime.utcnow()
    b.kitchen_user_id = user.id
    b.status = BatchStatus.pending_inspection

    detected = evaluate_after_submit(db, b)
    recompute_status(b)
    db.commit()
    db.refresh(b)
    return batch_to_dict(b)


@router.get("/batches", response_model=BatchListOut, summary="后厨批次列表")
def list_my_batches(
    status: BatchStatus | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_kitchen),
):
    stmt = select(Batch).where(Batch.kitchen_user_id == user.id)
    if status is not None:
        stmt = stmt.where(Batch.status == status)
    total = db.scalars(select(func.count()).select_from(stmt.subquery())).one()
    rows = list(
        db.scalars(stmt.order_by(Batch.id.desc()).offset((page - 1) * size).limit(size))
    )
    return {"total": total, "items": [batch_to_dict(b) for b in rows]}
