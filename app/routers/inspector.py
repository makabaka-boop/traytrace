"""Inspector endpoints: record inspection results (抽检)."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import config
from app.database import get_db
from app.deps import require_inspector
from app.models import Batch, User
from app.schemas import BatchInspect, BatchOut
from app.serializers import serialize_batch
from app.services.status_engine import _now, get_active_rule, has_severe_problem, refresh_batch

router = APIRouter(prefix="/api/inspector", tags=["抽检员"])


@router.get("/pending", response_model=list[BatchOut], summary="待抽检清单")
def pending_list(
    current: User = Depends(require_inspector),
    db: Session = Depends(get_db),
):
    """已提交但尚未完成抽检的批次.

    同时包含 pending_inspection 与因异常/超时被留置 (exception_hold) 的批次,
    避免超时批次从清单中消失导致无法处理.
    """
    batches = db.scalars(
        select(Batch).where(
            Batch.submit_time.is_not(None),
            Batch.recheck_time.is_(None),
            Batch.status.in_([
                config.STATUS_PENDING_INSPECTION,
                config.STATUS_EXCEPTION_HOLD,
            ]),
        ).order_by(Batch.submit_time)
    ).all()
    return [serialize_batch(b) for b in batches]


@router.post("/batches/{batch_id}/inspect", response_model=BatchOut, summary="记录抽检结果")
def inspect_batch(
    batch_id: int,
    payload: BatchInspect,
    current: User = Depends(require_inspector),
    db: Session = Depends(get_db),
):
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在")
    if batch.submit_time is None:
        raise HTTPException(status_code=409, detail="批次尚未由后厨提交, 无法抽检")
    if batch.status == config.STATUS_SUSPENDED:
        raise HTTPException(status_code=409, detail="批次已暂停使用, 无法抽检")
    # 已放行的批次不可再被改判
    if batch.released is True:
        raise HTTPException(status_code=409, detail="批次已放行, 不可再次抽检或改判")

    # 抽检数量需满足最低抽检比例
    rule = get_active_rule(db)
    if rule is not None and batch.batch_quantity:
        min_required = int(batch.batch_quantity * rule.min_inspection_ratio + 0.9999)
        if payload.inspection_quantity < min_required:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"抽检数量不足, 至少需抽检 {min_required} 件 (批次 {batch.batch_quantity} 件)",
            )

    # 记录抽检结果
    batch.inspection_quantity = payload.inspection_quantity
    batch.cleanliness_result = payload.cleanliness_result
    batch.breakage_recheck_quantity = payload.breakage_recheck_quantity
    batch.handling_opinion = payload.handling_opinion
    batch.recheck_time = _now()

    # 重新识别问题(基于最新录入)以判断是否允许放行
    db.flush()
    refresh_batch(db, batch)

    # 放行门禁: 洁净度必须合格、无严重异常、且要求放行才可放行
    if payload.released:
        blockers = []
        if batch.cleanliness_result != config.CLEANLINESS_PASS:
            blockers.append("洁净度不合格")
        if has_severe_problem(batch):
            severe = {config.PROBLEM_LABELS.get(p.problem_type, p.problem_type)
                      for p in batch.problems if p.is_severe}
            blockers.append("存在严重异常: " + "、".join(sorted(severe)))
        if blockers:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="不满足放行条件: " + "; ".join(blockers),
            )
        batch.released = True
    else:
        batch.released = False

    db.flush()
    refresh_batch(db, batch)
    db.commit()
    db.refresh(batch)
    return serialize_batch(batch)
