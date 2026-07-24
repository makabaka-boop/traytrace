"""Query, filtering, statistics + admin suspend/resume endpoints."""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.database import get_db
from app.deps import get_current_user, require_admin
from app.models import (
    Alert,
    Batch,
    BatchDisposition,
    BatchProblem,
    BatchRecheck,
    Crew,
    PlateType,
    User,
    WashLine,
)
from app.schemas import BatchOut, MessageOut
from app.serializers import serialize_batch
from app.services.status_engine import refresh_batch

router = APIRouter(prefix="/api", tags=["查询与统计"])


def _scope_crew(stmt, current: User):
    """后厨人员的统计/查询仅限本班组数据, 避免看到其它班组统计."""
    if current.role == config.ROLE_KITCHEN:
        # 未绑定班组的后厨账号看不到任何批次
        stmt = stmt.where(Batch.crew_id == (current.crew_id or -1))
    return stmt


def _apply_filters(
    stmt,
    wash_line_id: Optional[int],
    plate_type_id: Optional[int],
    crew_id: Optional[int],
    status_: Optional[str],
    problem_type: Optional[str],
    date_from: Optional[datetime],
    date_to: Optional[datetime],
):
    if wash_line_id is not None:
        stmt = stmt.where(Batch.wash_line_id == wash_line_id)
    if plate_type_id is not None:
        stmt = stmt.where(Batch.plate_type_id == plate_type_id)
    if crew_id is not None:
        stmt = stmt.where(Batch.crew_id == crew_id)
    if status_ is not None:
        stmt = stmt.where(Batch.status == status_)
    if problem_type is not None:
        stmt = stmt.where(
            Batch.id.in_(
                select(BatchProblem.batch_id).where(BatchProblem.problem_type == problem_type)
            )
        )
    if date_from is not None:
        stmt = stmt.where(Batch.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Batch.created_at <= date_to)
    return stmt


@router.get("/batches", response_model=list[BatchOut], summary="多条件查询批次")
def query_batches(
    wash_line_id: Optional[int] = Query(None, description="清洗线"),
    plate_type_id: Optional[int] = Query(None, description="餐盘类型"),
    crew_id: Optional[int] = Query(None, description="班组"),
    status_: Optional[str] = Query(None, alias="status", description="批次状态"),
    problem_type: Optional[str] = Query(None, description="问题类型"),
    date_from: Optional[datetime] = Query(None, description="建档起始时间"),
    date_to: Optional[datetime] = Query(None, description="建档截止时间"),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if status_ is not None and status_ not in config.ALL_STATUSES:
        raise HTTPException(status_code=422, detail=f"status 必须是 {config.ALL_STATUSES} 之一")
    if problem_type is not None and problem_type not in config.ALL_PROBLEM_TYPES:
        raise HTTPException(status_code=422, detail=f"problem_type 必须是 {config.ALL_PROBLEM_TYPES} 之一")

    stmt = select(Batch)
    stmt = _apply_filters(
        stmt, wash_line_id, plate_type_id, crew_id, status_, problem_type, date_from, date_to
    )
    # kitchen staff only see their own crew
    if current.role == config.ROLE_KITCHEN:
        stmt = stmt.where(Batch.crew_id == current.crew_id)
    stmt = stmt.order_by(Batch.id.desc())
    return [serialize_batch(b) for b in db.scalars(stmt).all()]


@router.get("/batches/{batch_id}", response_model=BatchOut, summary="批次详情")
def get_batch(
    batch_id: int,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在")
    if current.role == config.ROLE_KITCHEN and batch.crew_id != current.crew_id:
        raise HTTPException(status_code=403, detail="无权查看其它班组批次")
    return serialize_batch(batch)


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------
@router.get("/stats/anomaly-ranking", summary="异常批次排行")
def anomaly_ranking(
    limit: int = Query(10, ge=1, le=100),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """按批次的异常问题数量排行 (只统计存在问题的批次)."""
    stmt = (
        select(
            Batch.id,
            Batch.batch_number,
            Batch.wash_line_id,
            Batch.plate_type_id,
            Batch.crew_id,
            func.count(BatchProblem.id).label("problem_count"),
            func.max(BatchProblem.is_severe).label("has_severe"),
        )
        .join(BatchProblem, BatchProblem.batch_id == Batch.id)
        .group_by(Batch.id)
        .order_by(func.count(BatchProblem.id).desc(), Batch.id)
        .limit(limit)
    )
    stmt = _scope_crew(stmt, current)
    rows = db.execute(stmt).all()
    return [
        {
            "batch_id": r.id,
            "batch_number": r.batch_number,
            "wash_line_id": r.wash_line_id,
            "plate_type_id": r.plate_type_id,
            "crew_id": r.crew_id,
            "problem_count": r.problem_count,
            "has_severe": bool(r.has_severe),
        }
        for r in rows
    ]


@router.get("/stats/pending-inspection", response_model=list[BatchOut], summary="待抽检清单")
def pending_inspection_stat(
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batches = db.scalars(
        _scope_crew(
            select(Batch).where(
                Batch.submit_time.is_not(None),
                Batch.recheck_time.is_(None),
                Batch.status.in_([
                    config.STATUS_PENDING_INSPECTION,
                    config.STATUS_EXCEPTION_HOLD,
                ]),
            ),
            current,
        ).order_by(Batch.submit_time)
    ).all()
    return [serialize_batch(b) for b in batches]


@router.get("/stats/wash-line-pass-rate", summary="清洗线合格率")
def wash_line_pass_rate(
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """每条清洗线: 已抽检批次数、放行(合格)批次数、合格率."""
    lines = db.scalars(select(WashLine)).all()
    result = []
    for line in lines:
        inspected = db.scalar(
            _scope_crew(
                select(func.count(Batch.id)).where(
                    Batch.wash_line_id == line.id, Batch.recheck_time.is_not(None)
                ),
                current,
            )
        ) or 0
        released = db.scalar(
            _scope_crew(
                select(func.count(Batch.id)).where(
                    Batch.wash_line_id == line.id, Batch.released.is_(True)
                ),
                current,
            )
        ) or 0
        rate = round(released / inspected, 4) if inspected else None
        result.append({
            "wash_line_id": line.id,
            "wash_line_name": line.name,
            "inspected_count": inspected,
            "released_count": released,
            "pass_rate": rate,
        })
    return result


@router.get("/stats/plate-type-anomaly", summary="餐盘类型异常分布")
def plate_type_anomaly(
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """每种餐盘类型的异常批次数量与问题类型分布."""
    types = db.scalars(select(PlateType)).all()
    result = []
    for pt in types:
        anomaly_batches = db.scalar(
            _scope_crew(
                select(func.count(func.distinct(Batch.id)))
                .select_from(Batch)
                .join(BatchProblem, BatchProblem.batch_id == Batch.id)
                .where(Batch.plate_type_id == pt.id),
                current,
            )
        ) or 0
        # per problem-type counts
        breakdown_rows = db.execute(
            _scope_crew(
                select(BatchProblem.problem_type, func.count(BatchProblem.id))
                .join(Batch, BatchProblem.batch_id == Batch.id)
                .where(Batch.plate_type_id == pt.id),
                current,
            )
            .group_by(BatchProblem.problem_type)
        ).all()
        breakdown = {
            pt_type: {"count": cnt, "label": config.PROBLEM_LABELS.get(pt_type, pt_type)}
            for pt_type, cnt in breakdown_rows
        }
        result.append({
            "plate_type_id": pt.id,
            "plate_type_name": pt.name,
            "anomaly_batch_count": anomaly_batches,
            "problem_breakdown": breakdown,
        })
    return result


@router.get("/stats/summary", summary="总体状态与问题统计")
def summary(
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    status_rows = db.execute(
        _scope_crew(
            select(Batch.status, func.count(Batch.id)), current
        ).group_by(Batch.status)
    ).all()
    status_counts = {
        s: {"count": 0, "label": config.STATUS_LABELS.get(s)} for s in config.ALL_STATUSES
    }
    for s, cnt in status_rows:
        status_counts.setdefault(s, {"count": 0, "label": config.STATUS_LABELS.get(s)})
        status_counts[s]["count"] = cnt

    problem_rows = db.execute(
        _scope_crew(
            select(BatchProblem.problem_type, func.count(BatchProblem.id))
            .join(Batch, BatchProblem.batch_id == Batch.id),
            current,
        ).group_by(BatchProblem.problem_type)
    ).all()
    problem_counts = {
        p: {"count": 0, "label": config.PROBLEM_LABELS.get(p)} for p in config.ALL_PROBLEM_TYPES
    }
    for p, cnt in problem_rows:
        problem_counts.setdefault(p, {"count": 0, "label": config.PROBLEM_LABELS.get(p)})
        problem_counts[p]["count"] = cnt

    total = db.scalar(_scope_crew(select(func.count(Batch.id)), current)) or 0

    # 处置动作分布
    disp_rows = db.execute(
        _scope_crew(
            select(BatchDisposition.action, func.count(BatchDisposition.id))
            .join(Batch, BatchDisposition.batch_id == Batch.id),
            current,
        ).group_by(BatchDisposition.action)
    ).all()
    disposition_counts = {
        a: {"count": 0, "label": config.DISPOSITION_LABELS.get(a)}
        for a in config.ALL_DISPOSITION_ACTIONS
    }
    for a, cnt in disp_rows:
        disposition_counts.setdefault(a, {"count": 0, "label": config.DISPOSITION_LABELS.get(a)})
        disposition_counts[a]["count"] = cnt

    # 复检结果分布
    rc_rows = db.execute(
        _scope_crew(
            select(BatchRecheck.result, func.count(BatchRecheck.id))
            .join(Batch, BatchRecheck.batch_id == Batch.id),
            current,
        ).group_by(BatchRecheck.result)
    ).all()
    recheck_counts = {
        r: {"count": 0, "label": config.RECHECK_LABELS.get(r)}
        for r in config.ALL_RECHECK_RESULTS
    }
    for r, cnt in rc_rows:
        recheck_counts.setdefault(r, {"count": 0, "label": config.RECHECK_LABELS.get(r)})
        recheck_counts[r]["count"] = cnt

    # 提醒状态分布 (后厨仅本班组)
    alert_stmt = select(Alert.status, func.count(Alert.id))
    if current.role == config.ROLE_KITCHEN:
        alert_stmt = alert_stmt.where(Alert.crew_id == (current.crew_id or -1))
    alert_rows = db.execute(alert_stmt.group_by(Alert.status)).all()
    alert_counts = {
        s: {"count": 0, "label": config.ALERT_LABELS.get(s)}
        for s in config.ALL_ALERT_STATUSES
    }
    for s, cnt in alert_rows:
        alert_counts.setdefault(s, {"count": 0, "label": config.ALERT_LABELS.get(s)})
        alert_counts[s]["count"] = cnt

    return {
        "total_batches": total,
        "status_counts": status_counts,
        "problem_counts": problem_counts,
        "disposition_counts": disposition_counts,
        "recheck_counts": recheck_counts,
        "alert_counts": alert_counts,
    }


# ---------------------------------------------------------------------------
# Admin: suspend / resume / recompute
# ---------------------------------------------------------------------------
@router.post(
    "/admin/batches/{batch_id}/suspend",
    response_model=BatchOut,
    summary="暂停使用批次",
    dependencies=[Depends(require_admin)],
)
def suspend_batch(batch_id: int, db: Session = Depends(get_db)):
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在")
    if batch.status == config.STATUS_SUSPENDED:
        raise HTTPException(status_code=409, detail="批次已处于暂停使用状态")
    # save the pre-suspension status so resume restores it correctly
    batch.previous_status = batch.status
    batch.status = config.STATUS_SUSPENDED
    db.commit()
    db.refresh(batch)
    return serialize_batch(batch)


@router.post(
    "/admin/batches/{batch_id}/resume",
    response_model=BatchOut,
    summary="恢复暂停批次",
    dependencies=[Depends(require_admin)],
)
def resume_batch(batch_id: int, db: Session = Depends(get_db)):
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在")
    if batch.status != config.STATUS_SUSPENDED:
        raise HTTPException(status_code=409, detail="批次未处于暂停使用状态")
    # restore to previous status then recompute so anomalies re-apply correctly
    batch.status = batch.previous_status or config.STATUS_PENDING_CLEANING
    batch.previous_status = None
    db.flush()
    refresh_batch(db, batch)
    db.commit()
    db.refresh(batch)
    return serialize_batch(batch)


@router.post(
    "/admin/batches/recompute",
    response_model=MessageOut,
    summary="全量重算异常与状态(用于超时检测)",
    dependencies=[Depends(require_admin)],
)
def recompute_all(db: Session = Depends(get_db)):
    batches = db.scalars(select(Batch)).all()
    for batch in batches:
        if batch.status == config.STATUS_SUSPENDED:
            continue
        refresh_batch(db, batch)
    db.commit()
    return MessageOut(message=f"已重算 {len(batches)} 个批次的异常与状态")
