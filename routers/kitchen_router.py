from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from anomaly_service import apply_anomalies_to_batch
from database import get_db
from deps import get_current_user, require_kitchen
from models import (
    Batch,
    BatchStatus,
    CleaningLine,
    PlateType,
    Team,
    User,
    UserRole,
)
from schemas import (
    BatchCreate,
    BatchResponse,
    BatchSubmitRequest,
)

router = APIRouter(prefix="/api/kitchen", tags=["后厨人员接口"])


def _check_team_access(batch: Batch, current_user: User):
    if current_user.role == UserRole.admin:
        return
    if current_user.team_id is None:
        raise HTTPException(status_code=403, detail="当前用户未分配班组，无法操作批次")
    if batch.team_id != current_user.team_id:
        raise HTTPException(status_code=403, detail="无权操作其他班组的批次")


def batch_to_response(db: Session, batch: Batch) -> dict:
    damage_ratio = None
    if batch.quantity > 0:
        damage_ratio = batch.damaged_quantity / batch.quantity
    disinfection_duration = None
    if batch.cleaning_start_time and batch.disinfection_end_time:
        disinfection_duration = (batch.disinfection_end_time - batch.cleaning_start_time).total_seconds() / 60.0

    inspection_resp = None
    if batch.inspection:
        inspection_resp = {
            "id": batch.inspection.id,
            "batch_id": batch.inspection.batch_id,
            "inspector_id": batch.inspection.inspector_id,
            "inspection_quantity": batch.inspection.inspection_quantity,
            "cleanliness_result": batch.inspection.cleanliness_result.value if batch.inspection.cleanliness_result else None,
            "damage_review": batch.inspection.damage_review,
            "released": batch.inspection.released,
            "processing_opinion": batch.inspection.processing_opinion,
            "review_time": batch.inspection.review_time,
            "created_at": batch.inspection.created_at,
        }

    anomalies_resp = []
    for a in batch.anomalies:
        anomalies_resp.append({
            "id": a.id,
            "batch_id": a.batch_id,
            "anomaly_type": a.anomaly_type.value,
            "description": a.description,
            "detected_at": a.detected_at,
            "resolved": a.resolved,
        })

    return {
        "id": batch.id,
        "batch_number": batch.batch_number,
        "cleaning_line_id": batch.cleaning_line_id,
        "cleaning_line_name": batch.cleaning_line.name if batch.cleaning_line else None,
        "plate_type_id": batch.plate_type_id,
        "plate_type_name": batch.plate_type.name if batch.plate_type else None,
        "team_id": batch.team_id,
        "team_name": batch.team.name if batch.team else None,
        "status": batch.status.value if isinstance(batch.status, BatchStatus) else batch.status,
        "quantity": batch.quantity,
        "damaged_quantity": batch.damaged_quantity,
        "damage_ratio": damage_ratio,
        "cleaning_start_time": batch.cleaning_start_time,
        "disinfection_end_time": batch.disinfection_end_time,
        "disinfection_duration_minutes": disinfection_duration,
        "exception_note": batch.exception_note,
        "submitted_by": batch.submitted_by,
        "submitted_at": batch.submitted_at,
        "created_at": batch.created_at,
        "updated_at": batch.updated_at,
        "inspection": inspection_resp,
        "anomalies": anomalies_resp,
    }


@router.post("/batches", response_model=BatchResponse, summary="创建批次（建档）")
def create_batch(
    data: BatchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen),
):
    cl = db.query(CleaningLine).filter(CleaningLine.id == data.cleaning_line_id).first()
    if not cl:
        raise HTTPException(status_code=404, detail="清洗线不存在")
    pt = db.query(PlateType).filter(PlateType.id == data.plate_type_id).first()
    if not pt:
        raise HTTPException(status_code=404, detail="餐盘类型不存在")

    effective_team_id = data.team_id
    if current_user.role != UserRole.admin:
        if current_user.team_id is None:
            raise HTTPException(status_code=403, detail="当前用户未分配班组，无法创建批次")
        effective_team_id = current_user.team_id

    tm = db.query(Team).filter(Team.id == effective_team_id).first()
    if not tm:
        raise HTTPException(status_code=404, detail="班组不存在")

    existing = db.query(Batch).filter(
        Batch.cleaning_line_id == data.cleaning_line_id,
        Batch.batch_number == data.batch_number,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="同一清洗线同一批次编号不可重复建档")

    batch = Batch(
        batch_number=data.batch_number,
        cleaning_line_id=data.cleaning_line_id,
        plate_type_id=data.plate_type_id,
        team_id=effective_team_id,
        status=BatchStatus.pending_cleaning,
    )
    db.add(batch)
    db.commit()
    db.refresh(batch)
    return batch_to_response(db, batch)


@router.put("/batches/{batch_id}/start", response_model=BatchResponse, summary="开始清洗")
def start_cleaning(
    batch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen),
):
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="批次不存在")
    _check_team_access(batch, current_user)
    if batch.status not in (BatchStatus.pending_cleaning,):
        raise HTTPException(status_code=400, detail=f"当前状态{batch.status.value}不允许开始清洗")
    batch.status = BatchStatus.cleaning
    batch.cleaning_start_time = datetime.utcnow()
    db.commit()
    db.refresh(batch)
    return batch_to_response(db, batch)


@router.put("/batches/{batch_id}/submit", response_model=BatchResponse, summary="提交批次记录（消毒完成、填写数量等）")
def submit_batch(
    batch_id: int,
    data: BatchSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen),
):
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="批次不存在")
    _check_team_access(batch, current_user)
    if batch.status not in (BatchStatus.cleaning, BatchStatus.pending_cleaning):
        raise HTTPException(status_code=400, detail=f"当前状态{batch.status.value}不允许提交批次")

    batch.cleaning_start_time = data.cleaning_start_time
    batch.disinfection_end_time = data.disinfection_end_time
    batch.quantity = data.quantity
    batch.damaged_quantity = data.damaged_quantity
    batch.exception_note = data.exception_note
    batch.submitted_by = current_user.id
    batch.submitted_at = datetime.utcnow()
    batch.status = BatchStatus.pending_inspection

    batch = apply_anomalies_to_batch(db, batch)

    db.commit()
    db.refresh(batch)
    return batch_to_response(db, batch)


@router.get("/batches", response_model=list[BatchResponse], summary="查询本班组批次列表")
def list_my_batches(
    team_id: Optional[int] = None,
    status: Optional[BatchStatus] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen),
):
    q = db.query(Batch)
    if current_user.role != UserRole.admin:
        if current_user.team_id is None:
            return []
        q = q.filter(Batch.team_id == current_user.team_id)
    elif team_id:
        q = q.filter(Batch.team_id == team_id)
    if status:
        q = q.filter(Batch.status == status)
    q = q.order_by(Batch.created_at.desc())
    q = q.offset((page - 1) * page_size).limit(page_size)
    batches = q.all()
    return [batch_to_response(db, b) for b in batches]


@router.get("/batches/{batch_id}", response_model=BatchResponse, summary="获取批次详情")
def get_batch(
    batch_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen),
):
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="批次不存在")
    _check_team_access(batch, current_user)
    return batch_to_response(db, batch)
