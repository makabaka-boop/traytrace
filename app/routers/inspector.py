from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_inspector
from ..models import (
    AnomalySeverity,
    Batch,
    BatchStatus,
    CleaningLine,
    DishType,
    Team,
    User,
)
from ..rules import evaluate_after_inspect, recompute_status, run_time_based_checks
from ..schemas import (
    BatchInspect,
    BatchListOut,
    BatchOut,
    PendingInspectionItem,
    PendingInspectionOut,
)
from ..serializers import batch_to_dict

router = APIRouter(prefix="/api/inspector", tags=["抽检员"], dependencies=[Depends(require_inspector)])


def _get_batch_or_404(db: Session, bid: int) -> Batch:
    b = db.get(Batch, bid)
    if b is None:
        raise HTTPException(status_code=404, detail=f"批次不存在: id={bid}")
    return b


@router.get("/pending", response_model=PendingInspectionOut, summary="待抽检清单(含超时标记)")
def pending_list(
    line_id: int | None = Query(None),
    dish_type_id: int | None = Query(None),
    team_id: int | None = Query(None),
    db: Session = Depends(get_db),
):
    run_time_based_checks(db)
    db.commit()
    now = datetime.utcnow()
    stmt = select(Batch).where(
        or_(
            Batch.status == BatchStatus.pending_inspection,
            and_(
                Batch.status == BatchStatus.exception_hold,
                Batch.kitchen_submit_time.is_not(None),
                Batch.inspect_time.is_(None),
            ),
        )
    )
    if line_id:
        stmt = stmt.where(Batch.cleaning_line_id == line_id)
    if dish_type_id:
        stmt = stmt.where(Batch.dish_type_id == dish_type_id)
    if team_id:
        stmt = stmt.where(Batch.team_id == team_id)
    rows = list(db.scalars(stmt.order_by(Batch.kitchen_submit_time.asc())))
    items: list[PendingInspectionItem] = []
    for b in rows:
        wait = int((now - b.kitchen_submit_time).total_seconds()) if b.kitchen_submit_time else 0
        critical = any(not a.resolved and a.severity == AnomalySeverity.high for a in b.anomalies)
        items.append(
            PendingInspectionItem(
                batch_id=b.id,
                batch_no=b.batch_no,
                status=b.status,
                cleaning_line=b.cleaning_line.name if b.cleaning_line else str(b.cleaning_line_id),
                dish_type=b.dish_type.name if b.dish_type else str(b.dish_type_id),
                team=b.team.name if b.team else str(b.team_id),
                kitchen_submit_time=b.kitchen_submit_time or b.updated_at,
                wait_seconds=wait,
                has_critical_anomaly=critical,
            )
        )
    return PendingInspectionOut(total=len(items), items=items)


@router.post("/batches/{bid}/inspect", response_model=BatchOut, summary="抽检员记录抽检结果并决定放行")
def inspect_batch(
    bid: int,
    body: BatchInspect,
    db: Session = Depends(get_db),
    user: User = Depends(require_inspector),
):
    b = _get_batch_or_404(db, bid)
    if b.status not in (BatchStatus.pending_inspection, BatchStatus.exception_hold, BatchStatus.suspended):
        raise HTTPException(status_code=400, detail=f"当前状态 {b.status.value} 不允许抽检")
    if b.status == BatchStatus.suspended:
        raise HTTPException(status_code=400, detail="批次已暂停使用，需管理员恢复后再抽检")
    if body.inspect_quantity > (b.quantity or 0):
        raise HTTPException(status_code=400, detail="抽检数量不能超过批次数量")

    b.inspector_user_id = user.id
    b.inspect_quantity = body.inspect_quantity
    b.cleanliness_score = body.cleanliness_score
    b.breakage_recheck = body.breakage_recheck
    b.release_decision = body.release_decision
    b.handling_opinion = body.handling_opinion
    b.inspect_time = body.inspect_time or datetime.utcnow()

    if body.release_decision:
        b.status = BatchStatus.releasable
    else:
        b.status = BatchStatus.exception_hold

    evaluate_after_inspect(db, b)
    recompute_status(b)
    db.commit()
    db.refresh(b)
    return batch_to_dict(b)


@router.get("/batches", response_model=BatchListOut, summary="抽检员批次列表")
def list_inspector_batches(
    status: BatchStatus | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Batch)
    if status is not None:
        stmt = stmt.where(Batch.status == status)
    total = db.scalars(select(func.count()).select_from(stmt.subquery())).one()
    rows = list(db.scalars(stmt.order_by(Batch.id.desc()).offset((page - 1) * size).limit(size)))
    return {"total": total, "items": [batch_to_dict(b) for b in rows]}
