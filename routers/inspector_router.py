from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from anomaly_service import apply_anomalies_to_batch
from database import get_db
from deps import get_current_user, require_inspector
from models import (
    AnomalyRecord,
    AnomalyType,
    Batch,
    BatchStatus,
    CleanlinessResult,
    CleaningLine,
    Inspection,
    PlateType,
    Team,
    User,
)
from schemas import (
    BatchResponse,
    InspectionSubmitRequest,
)

router = APIRouter(prefix="/api/inspector", tags=["抽检员接口"])


def batch_to_response(db: Session, batch: Batch) -> dict:
    from routers.kitchen_router import batch_to_response as _b2r
    return _b2r(db, batch)


@router.get("/batches/pending", summary="获取待抽检批次清单")
def list_pending_batches(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inspector),
):
    q = db.query(Batch).filter(
        Batch.status.in_([BatchStatus.pending_inspection, BatchStatus.anomaly_hold])
    ).order_by(Batch.submitted_at.asc())
    total = q.count()
    batches = q.offset((page - 1) * page_size).limit(page_size).all()
    items = []
    for b in batches:
        items.append({
            "batch_id": b.id,
            "batch_number": b.batch_number,
            "cleaning_line_name": b.cleaning_line.name if b.cleaning_line else None,
            "plate_type_name": b.plate_type.name if b.plate_type else None,
            "team_name": b.team.name if b.team else None,
            "quantity": b.quantity,
            "damaged_quantity": b.damaged_quantity,
            "submitted_at": b.submitted_at,
            "status": b.status.value,
            "anomalies": [{"type": a.anomaly_type.value, "description": a.description} for a in b.anomalies if not a.resolved],
        })
    return {"total": total, "items": items, "page": page, "page_size": page_size}


@router.post("/inspections/{batch_id}", response_model=BatchResponse, summary="提交抽检记录")
def submit_inspection(
    batch_id: int,
    data: InspectionSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inspector),
):
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="批次不存在")
    if batch.status not in (BatchStatus.pending_inspection, BatchStatus.anomaly_hold):
        raise HTTPException(status_code=400, detail=f"当前状态{batch.status.value}不允许抽检")

    if data.released is True:
        if data.cleanliness_result is None:
            raise HTTPException(status_code=400, detail="放行必须填写洁净度抽检结果")
        if data.cleanliness_result != CleanlinessResult.qualified:
            raise HTTPException(status_code=400, detail="洁净度结果不合格的批次不予放行")

        critical_types = {
            AnomalyType.disinfection_insufficient,
            AnomalyType.damage_ratio_high,
            AnomalyType.plate_type_concentrated,
        }
        unresolved_critical = db.query(AnomalyRecord).filter(
            AnomalyRecord.batch_id == batch_id,
            AnomalyRecord.resolved == False,
            AnomalyRecord.anomaly_type.in_(critical_types),
        ).all()
        if unresolved_critical:
            descriptions = "; ".join(a.description for a in unresolved_critical)
            raise HTTPException(
                status_code=400,
                detail=f"存在未解决的严重异常，不予放行：{descriptions}",
            )

    inspection = batch.inspection
    if inspection is None:
        inspection = Inspection(
            batch_id=batch_id,
            inspector_id=current_user.id,
        )
        db.add(inspection)
        db.flush()

    inspection.inspection_quantity = data.inspection_quantity
    inspection.cleanliness_result = data.cleanliness_result
    inspection.damage_review = data.damage_review
    inspection.released = data.released
    inspection.processing_opinion = data.processing_opinion
    inspection.review_time = datetime.utcnow()

    if data.released is True:
        batch.status = BatchStatus.releasable
        for a in batch.anomalies:
            if not a.resolved:
                a.resolved = True
    elif data.released is False:
        batch.status = BatchStatus.anomaly_hold

    missing = db.query(AnomalyRecord).filter(
        AnomalyRecord.batch_id == batch_id,
        AnomalyRecord.anomaly_type == AnomalyType.inspection_missing,
        AnomalyRecord.resolved == False,
    ).all()
    for m in missing:
        m.resolved = True

    batch = apply_anomalies_to_batch(db, batch)

    db.commit()
    db.refresh(batch)
    return batch_to_response(db, batch)


@router.put("/batches/{batch_id}/status", response_model=BatchResponse, summary="更新批次状态（放行/留置/暂停使用）")
def update_batch_status(
    batch_id: int,
    status: BatchStatus,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inspector),
):
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="批次不存在")
    allowed = {
        BatchStatus.anomaly_hold,
        BatchStatus.releasable,
        BatchStatus.suspended,
        BatchStatus.pending_inspection,
    }
    if status not in allowed:
        raise HTTPException(status_code=400, detail="不允许的状态转换")

    if status == BatchStatus.releasable:
        if not batch.inspection or batch.inspection.cleanliness_result is None:
            raise HTTPException(status_code=400, detail="尚未完成洁净度抽检，无法放行")
        if batch.inspection.cleanliness_result != CleanlinessResult.qualified:
            raise HTTPException(status_code=400, detail="洁净度结果不合格，不予放行")
        critical_types = {
            AnomalyType.disinfection_insufficient,
            AnomalyType.damage_ratio_high,
            AnomalyType.plate_type_concentrated,
        }
        unresolved_critical = db.query(AnomalyRecord).filter(
            AnomalyRecord.batch_id == batch_id,
            AnomalyRecord.resolved == False,
            AnomalyRecord.anomaly_type.in_(critical_types),
        ).all()
        if unresolved_critical:
            descriptions = "; ".join(a.description for a in unresolved_critical)
            raise HTTPException(status_code=400, detail=f"存在未解决的严重异常，不予放行：{descriptions}")
        for a in batch.anomalies:
            if not a.resolved:
                a.resolved = True

    batch.status = status
    db.commit()
    db.refresh(batch)
    return batch_to_response(db, batch)


@router.get("/batches/{batch_id}", response_model=BatchResponse, summary="获取批次详情")
def get_batch(
    batch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_inspector),
):
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="批次不存在")
    return batch_to_response(db, batch)
