from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, distinct, func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import AnomalyType, Batch, BatchAnomaly, BatchStatus, User
from ..schemas import BatchListOut, BatchOut
from ..serializers import batch_to_dict

router = APIRouter(prefix="/api/batches", tags=["批次查询"], dependencies=[Depends(get_current_user)])


@router.get("", response_model=BatchListOut, summary="批次查询(按清洗线/餐盘类型/班组/状态/问题类型/日期)")
def list_batches(
    cleaning_line_id: int | None = Query(None, description="清洗线ID"),
    dish_type_id: int | None = Query(None, description="餐盘类型ID"),
    team_id: int | None = Query(None, description="责任班组ID"),
    status: BatchStatus | None = Query(None, description="批次状态"),
    problem_type: AnomalyType | None = Query(None, description="问题类型(异常类型)"),
    start_date: datetime | None = Query(None, description="起始时间(创建时间>=)"),
    end_date: datetime | None = Query(None, description="截止时间(创建时间<=)"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(Batch)
    conds = []
    if cleaning_line_id is not None:
        conds.append(Batch.cleaning_line_id == cleaning_line_id)
    if dish_type_id is not None:
        conds.append(Batch.dish_type_id == dish_type_id)
    if team_id is not None:
        conds.append(Batch.team_id == team_id)
    if status is not None:
        conds.append(Batch.status == status)
    if start_date is not None:
        conds.append(Batch.created_at >= start_date)
    if end_date is not None:
        conds.append(Batch.created_at <= end_date)
    if problem_type is not None:
        sub = select(distinct(BatchAnomaly.batch_id)).where(
            BatchAnomaly.anomaly_type == problem_type,
            BatchAnomaly.resolved.is_(False),
        )
        conds.append(Batch.id.in_(sub))
    if conds:
        stmt = stmt.where(and_(*conds))

    total = db.scalars(select(func.count()).select_from(stmt.subquery())).one()
    rows = list(db.scalars(stmt.order_by(Batch.id.desc()).offset((page - 1) * size).limit(size)))
    return {"total": total, "items": [batch_to_dict(b) for b in rows]}


@router.get("/{bid}", response_model=BatchOut, summary="批次详情")
def get_batch(bid: int, db: Session = Depends(get_db)):
    b = db.get(Batch, bid)
    if b is None:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail=f"批次不存在: id={bid}")
    return batch_to_dict(b)
