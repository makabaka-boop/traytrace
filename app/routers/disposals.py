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
    Batch,
    BatchStatus,
    DisposalAction,
    DisposalRecord,
    User,
    UserRole,
)
from ..schemas import (
    BatchOut,
    DisposalConfirm,
    DisposalCreate,
    DisposalOut,
    Message,
)
from ..serializers import batch_to_dict

router = APIRouter(prefix="/api", tags=["处置与复检"])


def _get_batch_or_404(db: Session, bid: int) -> Batch:
    b = db.get(Batch, bid)
    if b is None:
        raise HTTPException(status_code=404, detail=f"批次不存在: id={bid}")
    return b


def _disposal_to_dict(d: DisposalRecord) -> dict:
    return {
        "id": d.id,
        "batch_id": d.batch_id,
        "action": d.action,
        "team_confirmed": d.team_confirmed,
        "note": d.note,
        "handler_id": d.handler_id,
        "handler_name": d.handler.display_name if d.handler else None,
        "handled_at": d.handled_at,
        "created_at": d.created_at,
    }


# ---------- Kitchen: create disposal ----------

@router.post(
    "/kitchen/batches/{bid}/disposals",
    response_model=DisposalOut,
    status_code=201,
    summary="后厨记录处置动作(复洗/重新消毒/报废)",
    dependencies=[Depends(require_kitchen)],
)
def create_disposal(
    bid: int,
    body: DisposalCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_kitchen),
):
    b = _get_batch_or_404(db, bid)
    if b.status not in (BatchStatus.exception_hold, BatchStatus.pending_inspection, BatchStatus.cleaning):
        raise HTTPException(status_code=400, detail=f"当前状态 {b.status.value} 不允许记录处置，需先处于异常留置/待抽检/清洗中")
    if body.action == DisposalAction.scrap:
        b.status = BatchStatus.suspended
        b.previous_status = None
        b.exception_note = (b.exception_note or "") + "\n[处置:报废] " + body.note
    else:
        if body.action == DisposalAction.rewash:
            b.cleaning_start_time = None
            b.disinfection_finish_time = None
            b.kitchen_submit_time = None
            b.status = BatchStatus.pending_cleaning
        elif body.action == DisposalAction.redisinfect:
            b.disinfection_finish_time = None
            b.kitchen_submit_time = None
            b.status = BatchStatus.cleaning if b.cleaning_start_time else BatchStatus.pending_cleaning
        b.exception_note = (b.exception_note or "") + f"\n[处置:{body.action.value}] " + body.note

    for al in b.alerts:
        if al.status != AlertStatus.resolved:
            al.status = AlertStatus.processing

    d = DisposalRecord(
        batch_id=bid,
        action=body.action,
        team_confirmed=body.team_confirmed,
        note=body.note,
        handler_id=user.id,
        handled_at=body.handled_at or datetime.utcnow(),
    )
    db.add(d)
    db.commit()
    db.refresh(d)
    return _disposal_to_dict(d)


@router.get(
    "/kitchen/batches/{bid}/disposals",
    response_model=list[DisposalOut],
    summary="查看某批次的处置记录",
    dependencies=[Depends(require_kitchen)],
)
def list_disposals_for_batch(bid: int, db: Session = Depends(get_db)):
    _get_batch_or_404(db, bid)
    rows = list(db.scalars(select(DisposalRecord).where(DisposalRecord.batch_id == bid).order_by(DisposalRecord.handled_at)))
    return [_disposal_to_dict(d) for d in rows]


@router.post(
    "/disposals/{did}/confirm",
    response_model=DisposalOut,
    summary="责任班组确认处置",
    dependencies=[Depends(require_kitchen)],
)
def confirm_disposal(did: int, body: DisposalConfirm, db: Session = Depends(get_db), user: User = Depends(require_kitchen)):
    d = db.get(DisposalRecord, did)
    if d is None:
        raise HTTPException(status_code=404, detail=f"处置记录不存在: id={did}")
    b = db.get(Batch, d.batch_id)
    if b is None:
        raise HTTPException(status_code=404, detail="对应批次不存在")
    if b.team_id is not None:
        from ..models import Team
        team = db.get(Team, b.team_id)
    d.team_confirmed = body.team_confirmed
    if body.note:
        d.note = d.note + "\n[班组确认] " + body.note
    db.commit()
    db.refresh(d)
    return _disposal_to_dict(d)


# ---------- Admin: list all disposals ----------

@router.get(
    "/admin/disposals",
    response_model=list[DisposalOut],
    summary="管理员查看全部处置记录",
    dependencies=[Depends(require_admin)],
)
def list_all_disposals(
    batch_id: int | None = Query(None),
    action: DisposalAction | None = Query(None),
    team_confirmed: bool | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(DisposalRecord)
    conds = []
    if batch_id is not None:
        conds.append(DisposalRecord.batch_id == batch_id)
    if action is not None:
        conds.append(DisposalRecord.action == action)
    if team_confirmed is not None:
        conds.append(DisposalRecord.team_confirmed == team_confirmed)
    if conds:
        stmt = stmt.where(and_(*conds))
    rows = list(db.scalars(stmt.order_by(DisposalRecord.handled_at.desc()).offset((page - 1) * size).limit(size)))
    return [_disposal_to_dict(d) for d in rows]
