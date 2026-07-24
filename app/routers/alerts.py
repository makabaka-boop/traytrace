from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, require_admin, require_kitchen
from ..models import (
    Alert,
    AlertStatus,
    AnomalyType,
    Batch,
    BatchAnomaly,
    Team,
    User,
    UserRole,
)
from ..schemas import AlertListOut, AlertOut, AlertResolve

router = APIRouter(prefix="/api", tags=["提醒"])


def _alert_to_dict(a: Alert) -> dict:
    return {
        "id": a.id,
        "batch_id": a.batch_id,
        "batch_no": a.batch.batch_no if a.batch else None,
        "anomaly_type": a.anomaly_type,
        "severity": a.severity,
        "status": a.status,
        "assigned_team_id": a.assigned_team_id,
        "team_name": a.team.name if a.team else None,
        "message": a.message,
        "created_at": a.created_at,
        "resolved_at": a.resolved_at,
        "resolved_by_id": a.resolved_by_id,
        "resolution_note": a.resolution_note,
    }


def _filtered_query(
    db: Session,
    *,
    team_id: int | None = None,
    problem_type: AnomalyType | None = None,
    status: AlertStatus | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    kitchen_user_team_id: int | None = None,
):
    stmt = select(Alert)
    conds = []
    if kitchen_user_team_id is not None:
        conds.append(Alert.assigned_team_id == kitchen_user_team_id)
    if team_id is not None:
        conds.append(Alert.assigned_team_id == team_id)
    if problem_type is not None:
        conds.append(Alert.anomaly_type == problem_type)
    if status is not None:
        conds.append(Alert.status == status)
    if start_date is not None:
        conds.append(Alert.created_at >= start_date)
    if end_date is not None:
        conds.append(Alert.created_at <= end_date)
    if conds:
        stmt = stmt.where(and_(*conds))
    return stmt


# ---------- Kitchen: team-scoped alerts ----------

@router.get(
    "/kitchen/alerts",
    response_model=AlertListOut,
    summary="后厨查看本班组待处理提醒",
    dependencies=[Depends(require_kitchen)],
)
def kitchen_alerts(
    status: AlertStatus | None = Query(None),
    problem_type: AnomalyType | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(require_kitchen),
):
    from ..models import DisposalRecord
    from sqlalchemy import distinct

    team_ids = set()
    batch_rows = db.scalars(select(Batch).where(Batch.kitchen_user_id == user.id)).all()
    for b in batch_rows:
        team_ids.add(b.team_id)

    stmt = select(Alert)
    conds = []
    if team_ids:
        conds.append(Alert.assigned_team_id.in_(team_ids))
    else:
        conds.append(Alert.id == -1)
    if status is not None:
        conds.append(Alert.status == status)
    if problem_type is not None:
        conds.append(Alert.anomaly_type == problem_type)
    if conds:
        stmt = stmt.where(and_(*conds))

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = db.scalars(count_stmt).one()
    rows = list(db.scalars(stmt.order_by(Alert.created_at.desc()).offset((page - 1) * size).limit(size)))
    return {"total": total, "items": [_alert_to_dict(a) for a in rows]}


# ---------- Admin: all alerts with filters ----------

@router.get(
    "/admin/alerts",
    response_model=AlertListOut,
    summary="管理员查看全部提醒(按班组/问题类型/状态/日期筛选)",
    dependencies=[Depends(require_admin)],
)
def admin_alerts(
    team_id: int | None = Query(None),
    problem_type: AnomalyType | None = Query(None),
    status: AlertStatus | None = Query(None),
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = _filtered_query(
        db,
        team_id=team_id,
        problem_type=problem_type,
        status=status,
        start_date=start_date,
        end_date=end_date,
    )
    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = db.scalars(count_stmt).one()
    rows = list(db.scalars(stmt.order_by(Alert.created_at.desc()).offset((page - 1) * size).limit(size)))
    return {"total": total, "items": [_alert_to_dict(a) for a in rows]}


# ---------- Resolve alert ----------

@router.post(
    "/alerts/{aid}/resolve",
    response_model=AlertOut,
    summary="处理/解除提醒",
)
def resolve_alert(
    aid: int,
    body: AlertResolve,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    a = db.get(Alert, aid)
    if a is None:
        raise HTTPException(status_code=404, detail=f"提醒不存在: id={aid}")

    if user.role == UserRole.kitchen:
        b = db.get(Batch, a.batch_id)
        if b is None:
            raise HTTPException(status_code=404, detail="对应批次不存在")
        user_team_ids = set()
        for bb in db.scalars(select(Batch).where(Batch.kitchen_user_id == user.id)).all():
            user_team_ids.add(bb.team_id)
        if a.assigned_team_id not in user_team_ids:
            raise HTTPException(status_code=403, detail="只能处理本班组的提醒")
    elif user.role not in (UserRole.admin, UserRole.inspector):
        raise HTTPException(status_code=403, detail="无权限处理提醒")

    a.status = body.status
    a.resolved_at = datetime.utcnow() if body.status == AlertStatus.resolved else None
    a.resolved_by_id = user.id
    a.resolution_note = body.resolution_note

    if body.status == AlertStatus.resolved:
        anomaly = db.get(BatchAnomaly, a.anomaly_id) if a.anomaly_id else None
        if anomaly and not anomaly.resolved:
            anomaly.resolved = True
            anomaly.resolved_at = datetime.utcnow()

    db.commit()
    db.refresh(a)
    return _alert_to_dict(a)
