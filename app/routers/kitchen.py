"""Kitchen staff endpoints: create & maintain batches (清洗/消毒/提交)."""
import re

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.database import get_db
from app.deps import require_kitchen
from app.models import Batch, Crew, PlateType, User, WashLine
from app.schemas import BatchCreate, BatchKitchenUpdate, BatchOut, MessageOut
from app.serializers import serialize_batch
from app.services.status_engine import (
    _now,
    get_active_rule,
    refresh_batch,
)

router = APIRouter(prefix="/api/kitchen", tags=["后厨人员"])


def _check_crew_scope(current: User, crew_id: int):
    """Kitchen staff may only operate on their own crew's batches."""
    if current.crew_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="当前后厨账号未绑定班组, 无法操作批次",
        )
    if current.crew_id != crew_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="无权操作其它班组的批次",
        )


def _validate_batch_number(db: Session, batch_number: str):
    rule = get_active_rule(db)
    if rule is None:
        return
    if not re.fullmatch(rule.number_pattern, batch_number):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"批次编号不符合规则 {rule.number_pattern}",
        )


def _get_batch_for_kitchen(db: Session, batch_id: int, current: User) -> Batch:
    batch = db.get(Batch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="批次不存在")
    _check_crew_scope(current, batch.crew_id)
    return batch


@router.post("/batches", response_model=BatchOut, status_code=201, summary="建档并记录清洗/消毒")
def create_batch(
    payload: BatchCreate,
    current: User = Depends(require_kitchen),
    db: Session = Depends(get_db),
):
    # crew scope: kitchen staff create batches for their own crew only
    _check_crew_scope(current, payload.crew_id)

    # referenced entities exist
    if db.get(WashLine, payload.wash_line_id) is None:
        raise HTTPException(status_code=404, detail="清洗线不存在")
    if db.get(PlateType, payload.plate_type_id) is None:
        raise HTTPException(status_code=404, detail="餐盘类型不存在")
    if db.get(Crew, payload.crew_id) is None:
        raise HTTPException(status_code=404, detail="责任班组不存在")

    _validate_batch_number(db, payload.batch_number)

    # 同一清洗线同一批次编号不可重复建档
    dup = db.scalars(
        select(Batch).where(
            Batch.wash_line_id == payload.wash_line_id,
            Batch.batch_number == payload.batch_number,
        )
    ).first()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="同一清洗线下该批次编号已建档, 不可重复",
        )

    batch = Batch(
        batch_number=payload.batch_number,
        wash_line_id=payload.wash_line_id,
        plate_type_id=payload.plate_type_id,
        crew_id=payload.crew_id,
        status=config.STATUS_PENDING_CLEANING,
        wash_start_time=payload.wash_start_time,
        disinfection_complete_time=payload.disinfection_complete_time,
        batch_quantity=payload.batch_quantity,
        breakage_quantity=payload.breakage_quantity,
        kitchen_exception_note=payload.kitchen_exception_note,
        created_by=current.id,
    )
    db.add(batch)
    db.flush()
    refresh_batch(db, batch)
    db.commit()
    db.refresh(batch)
    return serialize_batch(batch)


@router.get("/batches", response_model=list[BatchOut], summary="本班组批次列表")
def list_my_batches(
    current: User = Depends(require_kitchen),
    db: Session = Depends(get_db),
):
    if current.crew_id is None:
        return []
    batches = db.scalars(
        select(Batch).where(Batch.crew_id == current.crew_id).order_by(Batch.id.desc())
    ).all()
    return [serialize_batch(b) for b in batches]


@router.patch("/batches/{batch_id}", response_model=BatchOut, summary="修改未提交批次")
def update_batch(
    batch_id: int,
    payload: BatchKitchenUpdate,
    current: User = Depends(require_kitchen),
    db: Session = Depends(get_db),
):
    batch = _get_batch_for_kitchen(db, batch_id, current)
    if batch.submit_time is not None:
        raise HTTPException(status_code=409, detail="批次已提交, 不可再修改")
    if batch.status == config.STATUS_SUSPENDED:
        raise HTTPException(status_code=409, detail="批次已暂停使用, 不可修改")

    data = payload.model_dump(exclude_unset=True)
    if "plate_type_id" in data and db.get(PlateType, data["plate_type_id"]) is None:
        raise HTTPException(status_code=404, detail="餐盘类型不存在")
    if "crew_id" in data:
        _check_crew_scope(current, data["crew_id"])
        if db.get(Crew, data["crew_id"]) is None:
            raise HTTPException(status_code=404, detail="责任班组不存在")
    for k, v in data.items():
        setattr(batch, k, v)

    # 校验时间顺序: 消毒完成时间不得早于清洗开始时间 (基于合并后的最终值)
    if (
        batch.wash_start_time is not None
        and batch.disinfection_complete_time is not None
        and batch.disinfection_complete_time < batch.wash_start_time
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="消毒完成时间不能早于清洗开始时间",
        )

    db.flush()
    refresh_batch(db, batch)
    db.commit()
    db.refresh(batch)
    return serialize_batch(batch)


@router.post("/batches/{batch_id}/submit", response_model=BatchOut, summary="提交批次进入待抽检")
def submit_batch(
    batch_id: int,
    current: User = Depends(require_kitchen),
    db: Session = Depends(get_db),
):
    batch = _get_batch_for_kitchen(db, batch_id, current)
    if batch.submit_time is not None:
        raise HTTPException(status_code=409, detail="批次已提交")
    if batch.status == config.STATUS_SUSPENDED:
        raise HTTPException(status_code=409, detail="批次已暂停使用, 不可提交")

    # must have recorded core cleaning/disinfection info before submitting
    missing = []
    if batch.wash_start_time is None:
        missing.append("清洗开始时间")
    if batch.disinfection_complete_time is None:
        missing.append("消毒完成时间")
    if batch.batch_quantity is None:
        missing.append("批次数量")
    if batch.breakage_quantity is None:
        missing.append("破损数量")
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"提交前需先填写: {', '.join(missing)}",
        )

    batch.submit_time = _now()
    db.flush()
    refresh_batch(db, batch)
    db.commit()
    db.refresh(batch)
    return serialize_batch(batch)
