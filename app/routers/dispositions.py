"""Batch disposition (处置留痕) endpoints for kitchen staff and admin."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.database import get_db
from app.deps import get_current_user
from app.models import Batch, BatchDisposition, User
from app.schemas import BatchOut, DispositionCreate
from app.serializers import serialize_batch
from app.services.status_engine import _now, refresh_batch

router = APIRouter(prefix="/api/dispositions", tags=["批次处置"])


def _authorize(current: User, batch: Batch):
    """Admin can dispose any batch; kitchen only its own crew."""
    if current.role == config.ROLE_ADMIN:
        return
    if current.role == config.ROLE_KITCHEN:
        if current.crew_id is None or current.crew_id != batch.crew_id:
            raise HTTPException(status_code=403, detail="无权处置其它班组的批次")
        return
    raise HTTPException(status_code=403, detail="当前账号无权执行处置")


@router.post("/batches/{batch_id}", response_model=BatchOut, status_code=201, summary="记录处置动作")
def create_disposition(
    batch_id: int,
    payload: DispositionCreate,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在")
    _authorize(current, batch)

    # 只有异常留置的批次才需要处置
    if batch.status != config.STATUS_EXCEPTION_HOLD:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="仅异常留置批次可记录处置动作",
        )

    disp = BatchDisposition(
        batch_id=batch.id,
        action=payload.action,
        note=payload.note,
        handled_by=current.id,
        handled_by_name=current.full_name or current.username,
        handled_at=_now(),
    )
    db.add(disp)
    db.flush()

    # 报废 -> 暂停使用 (退出正常流程); 其它处置后进入待复检 (仍为异常留置直至复检通过)
    if payload.action == config.DISPOSITION_SCRAP:
        batch.previous_status = None
        batch.status = config.STATUS_SUSPENDED
        # close pending alerts on scrap
        for alert in batch.alerts:
            if alert.status == config.ALERT_OPEN:
                alert.status = config.ALERT_RESOLVED
                alert.resolved_at = _now()
        db.flush()
    else:
        refresh_batch(db, batch)

    db.commit()
    db.refresh(batch)
    return serialize_batch(batch)


@router.get("/batches/{batch_id}", response_model=BatchOut, summary="查看批次处置留痕")
def list_dispositions(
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
