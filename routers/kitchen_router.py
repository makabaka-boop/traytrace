from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from anomaly_service import apply_anomalies_to_batch
from database import get_db
from deps import get_current_user, require_kitchen
from models import (
    Alert,
    AlertStatus,
    AnomalyType,
    Batch,
    BatchStatus,
    CleaningLine,
    DisposalAction,
    DisposalRecord,
    PlateType,
    Team,
    User,
    UserRole,
)
from schemas import (
    BatchCreate,
    BatchResponse,
    BatchSubmitRequest,
    DisposalSubmitRequest,
    DisposalRecordResponse,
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

    disposals_resp = []
    for d in batch.disposals:
        disposals_resp.append({
            "id": d.id,
            "batch_id": d.batch_id,
            "action_type": d.action_type.value if isinstance(d.action_type, DisposalAction) else d.action_type,
            "team_confirmed": d.team_confirmed,
            "description": d.description,
            "disposed_by": d.disposed_by,
            "disposer_name": d.disposer.real_name if d.disposer else None,
            "disposed_at": d.disposed_at,
        })

    reinspections_resp = []
    for r in batch.reinspections:
        reinspections_resp.append({
            "id": r.id,
            "batch_id": r.batch_id,
            "inspector_id": r.inspector_id,
            "inspector_name": r.inspector.real_name if r.inspector else None,
            "result": r.result.value,
            "cleanliness_result": r.cleanliness_result.value if r.cleanliness_result else None,
            "damage_review": r.damage_review,
            "inspection_quantity": r.inspection_quantity,
            "opinion": r.opinion,
            "reinspection_time": r.reinspection_time,
        })

    alert_count = sum(1 for a in batch.alerts if a.status != AlertStatus.resolved)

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
        "disposals": disposals_resp,
        "reinspections": reinspections_resp,
        "alert_count": alert_count,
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


@router.post("/batches/{batch_id}/disposals", response_model=BatchResponse, summary="提交异常处置记录")
def submit_disposal(
    batch_id: int,
    data: DisposalSubmitRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen),
):
    batch = db.query(Batch).filter(Batch.id == batch_id).first()
    if not batch:
        raise HTTPException(status_code=404, detail="批次不存在")
    _check_team_access(batch, current_user)

    allowed_statuses = {BatchStatus.anomaly_hold, BatchStatus.pending_inspection, BatchStatus.suspended}
    if batch.status not in allowed_statuses:
        raise HTTPException(status_code=400, detail=f"当前状态{batch.status.value}不允许处置")

    disposal = DisposalRecord(
        batch_id=batch_id,
        action_type=data.action_type,
        team_confirmed=data.team_confirmed,
        description=data.description,
        disposed_by=current_user.id,
        disposed_at=datetime.utcnow(),
    )
    db.add(disposal)

    if data.action_type == DisposalAction.scrap:
        batch.status = BatchStatus.scrapped
        from anomaly_service import resolve_batch_anomalies_and_alerts
        resolve_batch_anomalies_and_alerts(db, batch_id)
        for a in db.query(Alert).filter(Alert.batch_id == batch_id, Alert.status != AlertStatus.resolved).all():
            a.status = AlertStatus.resolved
            a.resolved_at = datetime.utcnow()
    elif data.action_type in (DisposalAction.re_wash, DisposalAction.re_disinfect, DisposalAction.confirm):
        batch.status = BatchStatus.disposed
        for alert in db.query(Alert).filter(
            Alert.batch_id == batch_id,
            Alert.status == AlertStatus.pending,
        ).all():
            alert.status = AlertStatus.acknowledged
            alert.acknowledged_at = datetime.utcnow()

    db.commit()
    db.refresh(batch)
    return batch_to_response(db, batch)


@router.put("/alerts/{alert_id}/acknowledge", summary="确认提醒")
def acknowledge_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen),
):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="提醒不存在")
    if current_user.role != UserRole.admin:
        if current_user.team_id != alert.team_id:
            raise HTTPException(status_code=403, detail="无权操作其他班组的提醒")
    if alert.status == AlertStatus.pending:
        alert.status = AlertStatus.acknowledged
        alert.acknowledged_at = datetime.utcnow()
        db.commit()
    return {"id": alert.id, "status": alert.status.value}


@router.get("/alerts", summary="查询本班组提醒列表")
def list_my_alerts(
    status: Optional[AlertStatus] = None,
    anomaly_type: Optional[AnomalyType] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_kitchen),
):
    q = db.query(Alert)
    if current_user.role != UserRole.admin:
        if current_user.team_id is None:
            return {"total": 0, "items": [], "page": page, "page_size": page_size}
        q = q.filter(Alert.team_id == current_user.team_id)
    if status:
        q = q.filter(Alert.status == status)
    if anomaly_type:
        q = q.filter(Alert.anomaly_type == anomaly_type)
    total = q.count()
    alerts = q.order_by(Alert.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    items = []
    for a in alerts:
        items.append({
            "id": a.id,
            "batch_id": a.batch_id,
            "batch_number": a.batch.batch_number if a.batch else None,
            "anomaly_type": a.anomaly_type.value,
            "team_id": a.team_id,
            "team_name": a.team.name if a.team else None,
            "message": a.message,
            "status": a.status.value,
            "created_at": a.created_at,
            "acknowledged_at": a.acknowledged_at,
            "resolved_at": a.resolved_at,
        })
    return {"total": total, "items": items, "page": page, "page_size": page_size}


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
