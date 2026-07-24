from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, case, distinct
from sqlalchemy.orm import Session

from database import get_db
from deps import get_current_user
from models import (
    Alert,
    AlertStatus,
    AnomalyRecord,
    AnomalyType,
    Batch,
    BatchStatus,
    CleaningLine,
    DisposalAction,
    DisposalRecord,
    Inspection,
    PlateType,
    ReinspectionRecord,
    ReinspectionResult,
    Team,
    User,
)
from schemas import (
    AnomalyRankingResponse,
    CleaningLinePassRateResponse,
    PendingInspectionResponse,
    PlateTypeAnomalyDistributionResponse,
)

router = APIRouter(prefix="/api/query", tags=["查询与统计接口"])


def batch_to_response_dict(db: Session, batch: Batch) -> dict:
    from routers.kitchen_router import batch_to_response
    return batch_to_response(db, batch)


@router.get("/batches", summary="按条件筛选批次列表")
def query_batches(
    cleaning_line_id: Optional[int] = None,
    plate_type_id: Optional[int] = None,
    team_id: Optional[int] = None,
    status: Optional[BatchStatus] = None,
    anomaly_type: Optional[AnomalyType] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Batch)
    if cleaning_line_id:
        q = q.filter(Batch.cleaning_line_id == cleaning_line_id)
    if plate_type_id:
        q = q.filter(Batch.plate_type_id == plate_type_id)
    if team_id:
        q = q.filter(Batch.team_id == team_id)
    if status:
        q = q.filter(Batch.status == status)
    if start_date:
        q = q.filter(Batch.created_at >= start_date)
    if end_date:
        q = q.filter(Batch.created_at <= end_date)
    if anomaly_type:
        q = q.join(AnomalyRecord, AnomalyRecord.batch_id == Batch.id).filter(
            AnomalyRecord.anomaly_type == anomaly_type,
            AnomalyRecord.resolved == False,
        ).distinct(Batch.id)

    total = q.count()
    batches = q.order_by(Batch.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    items = [batch_to_response_dict(db, b) for b in batches]
    return {"total": total, "items": items, "page": page, "page_size": page_size}


@router.get("/statistics/anomaly-ranking", response_model=AnomalyRankingResponse, summary="异常批次排行")
def anomaly_ranking(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    limit: int = Query(10, ge=1, le=50),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    anomaly_q = db.query(
        AnomalyRecord.batch_id.label("batch_id"),
        func.count(AnomalyRecord.id).label("anomaly_count"),
        func.group_concat(AnomalyRecord.anomaly_type).label("anomaly_types_str"),
    ).filter(AnomalyRecord.resolved == False)

    if start_date:
        anomaly_q = anomaly_q.filter(AnomalyRecord.detected_at >= start_date)
    if end_date:
        anomaly_q = anomaly_q.filter(AnomalyRecord.detected_at <= end_date)

    anomaly_q = anomaly_q.group_by(AnomalyRecord.batch_id).subquery()

    q = db.query(
        Batch.id.label("batch_id"),
        Batch.batch_number,
        CleaningLine.name.label("cleaning_line_name"),
        PlateType.name.label("plate_type_name"),
        Team.name.label("team_name"),
        anomaly_q.c.anomaly_count,
        anomaly_q.c.anomaly_types_str,
    ).join(CleaningLine, Batch.cleaning_line_id == CleaningLine.id) \
     .join(PlateType, Batch.plate_type_id == PlateType.id) \
     .join(Team, Batch.team_id == Team.id) \
     .join(anomaly_q, anomaly_q.c.batch_id == Batch.id) \
     .order_by(anomaly_q.c.anomaly_count.desc()) \
     .limit(limit)

    rows = q.all()

    rankings = []
    for r in rows:
        types = sorted(set(t for t in (r.anomaly_types_str or "").split(",") if t))
        rankings.append({
            "batch_id": r.batch_id,
            "batch_number": r.batch_number,
            "cleaning_line_name": r.cleaning_line_name,
            "plate_type_name": r.plate_type_name,
            "team_name": r.team_name,
            "anomaly_count": int(r.anomaly_count),
            "anomaly_types": types,
        })
    return AnomalyRankingResponse(rankings=rankings)


@router.get("/statistics/pending-inspection", response_model=PendingInspectionResponse, summary="待抽检清单")
def pending_inspection_list(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(Batch).filter(
        Batch.status.in_([
            BatchStatus.pending_inspection,
            BatchStatus.anomaly_hold,
            BatchStatus.disposed,
            BatchStatus.reinspection_pending,
        ])
    ).order_by(Batch.submitted_at.asc())
    batches = q.all()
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
        })
    return PendingInspectionResponse(total=len(items), items=items)


@router.get("/statistics/cleaning-line-pass-rate", response_model=CleaningLinePassRateResponse, summary="清洗线合格率")
def cleaning_line_pass_rate(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    inspected_statuses = [
        BatchStatus.releasable,
        BatchStatus.anomaly_hold,
        BatchStatus.suspended,
        BatchStatus.scrapped,
        BatchStatus.disposed,
        BatchStatus.reinspection_pending,
    ]

    q = db.query(
        CleaningLine.id.label("cleaning_line_id"),
        CleaningLine.name.label("cleaning_line_name"),
        func.count(Batch.id).label("total_batches"),
        func.sum(case((Batch.status == BatchStatus.releasable, 1), else_=0)).label("passed_batches"),
    ).join(Batch, Batch.cleaning_line_id == CleaningLine.id) \
     .filter(Batch.status.in_(inspected_statuses))

    if start_date:
        q = q.filter(Batch.created_at >= start_date)
    if end_date:
        q = q.filter(Batch.created_at <= end_date)

    q = q.group_by(CleaningLine.id).order_by(CleaningLine.id)
    rows = q.all()

    lines = []
    for r in rows:
        total = r.total_batches or 0
        passed = r.passed_batches or 0
        rate = passed / total if total > 0 else 0.0
        lines.append({
            "cleaning_line_id": r.cleaning_line_id,
            "cleaning_line_name": r.cleaning_line_name,
            "total_batches": total,
            "passed_batches": passed,
            "pass_rate": round(rate, 4),
        })
    return CleaningLinePassRateResponse(lines=lines)


@router.get("/statistics/plate-type-anomaly-distribution", response_model=PlateTypeAnomalyDistributionResponse, summary="餐盘类型异常分布")
def plate_type_anomaly_distribution(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    batches_q = db.query(
        PlateType.id.label("plate_type_id"),
        PlateType.name.label("plate_type_name"),
        func.count(distinct(Batch.id)).label("total_batches"),
        func.count(distinct(case(
            (AnomalyRecord.id != None, Batch.id),
            else_=None,
        ))).label("anomaly_batches"),
    ).join(Batch, Batch.plate_type_id == PlateType.id) \
     .outerjoin(AnomalyRecord, (AnomalyRecord.batch_id == Batch.id) & (AnomalyRecord.resolved == False))

    if start_date:
        batches_q = batches_q.filter(Batch.created_at >= start_date)
    if end_date:
        batches_q = batches_q.filter(Batch.created_at <= end_date)

    batches_q = batches_q.group_by(PlateType.id)
    batch_rows = {r.plate_type_id: r for r in batches_q.all()}

    anomaly_q = db.query(
        Batch.plate_type_id,
        AnomalyRecord.anomaly_type,
        func.count(distinct(Batch.id)).label("cnt"),
    ).join(AnomalyRecord, AnomalyRecord.batch_id == Batch.id) \
     .filter(AnomalyRecord.resolved == False)

    if start_date:
        anomaly_q = anomaly_q.filter(AnomalyRecord.detected_at >= start_date)
    if end_date:
        anomaly_q = anomaly_q.filter(AnomalyRecord.detected_at <= end_date)

    anomaly_q = anomaly_q.group_by(Batch.plate_type_id, AnomalyRecord.anomaly_type)
    anomaly_map = {}
    for r in anomaly_q.all():
        anomaly_map.setdefault(r.plate_type_id, {})[r.anomaly_type.value] = int(r.cnt)

    distribution = []
    for pt_id, br in batch_rows.items():
        total = br.total_batches or 0
        anomaly = br.anomaly_batches or 0
        rate = anomaly / total if total > 0 else 0.0
        distribution.append({
            "plate_type_id": pt_id,
            "plate_type_name": br.plate_type_name,
            "total_batches": total,
            "anomaly_batches": anomaly,
            "anomaly_rate": round(rate, 4),
            "anomaly_types": anomaly_map.get(pt_id, {}),
        })
    return PlateTypeAnomalyDistributionResponse(distribution=distribution)


@router.get("/statistics/disposal-distribution", summary="处置动作分布统计")
def disposal_distribution(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(
        DisposalRecord.action_type,
        func.count(DisposalRecord.id).label("count"),
    )
    if start_date:
        q = q.filter(DisposalRecord.disposed_at >= start_date)
    if end_date:
        q = q.filter(DisposalRecord.disposed_at <= end_date)
    q = q.group_by(DisposalRecord.action_type)
    rows = q.all()
    total = sum(r.count for r in rows)
    distribution = {}
    for r in rows:
        action = r.action_type.value if isinstance(r.action_type, DisposalAction) else r.action_type
        distribution[action] = int(r.count)
    return {"total_disposals": total, "distribution": distribution}


@router.get("/statistics/reinspection-pass-rate", summary="复检通过率统计")
def reinspection_pass_rate(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(
        func.count(ReinspectionRecord.id).label("total"),
        func.sum(case((ReinspectionRecord.result == ReinspectionResult.passed, 1), else_=0)).label("passed"),
    )
    if start_date:
        q = q.filter(ReinspectionRecord.reinspection_time >= start_date)
    if end_date:
        q = q.filter(ReinspectionRecord.reinspection_time <= end_date)
    row = q.first()
    total = row.total or 0
    passed = row.passed or 0
    rate = passed / total if total > 0 else 0.0
    return {
        "total_reinspections": total,
        "passed_reinspections": passed,
        "pass_rate": round(rate, 4),
    }


@router.get("/statistics/alert-summary", summary="提醒汇总统计（按班组和类型）")
def alert_summary(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(
        Alert.team_id,
        Team.name.label("team_name"),
        Alert.status,
        Alert.anomaly_type,
        func.count(Alert.id).label("count"),
    ).join(Team, Team.id == Alert.team_id)

    if start_date:
        q = q.filter(Alert.created_at >= start_date)
    if end_date:
        q = q.filter(Alert.created_at <= end_date)

    q = q.group_by(Alert.team_id, Alert.status, Alert.anomaly_type)
    rows = q.all()

    by_team = {}
    for r in rows:
        tid = r.team_id
        if tid not in by_team:
            by_team[tid] = {"team_id": tid, "team_name": r.team_name, "alerts": {}}
        status_key = r.status.value
        atype_key = r.anomaly_type.value
        by_team[tid]["alerts"].setdefault(status_key, {})[atype_key] = int(r.count)

    total_pending = db.query(func.count(Alert.id)).filter(Alert.status == AlertStatus.pending).scalar() or 0
    total_acknowledged = db.query(func.count(Alert.id)).filter(Alert.status == AlertStatus.acknowledged).scalar() or 0
    total_resolved = db.query(func.count(Alert.id)).filter(Alert.status == AlertStatus.resolved).scalar() or 0

    return {
        "total_pending": total_pending,
        "total_acknowledged": total_acknowledged,
        "total_resolved": total_resolved,
        "by_team": list(by_team.values()),
    }


@router.get("/statistics/team-disposal-summary", summary="各班组处置效率统计")
def team_disposal_summary(
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    q = db.query(
        Team.id.label("team_id"),
        Team.name.label("team_name"),
        func.count(distinct(Batch.id)).label("total_batches"),
        func.count(distinct(case((DisposalRecord.id != None, Batch.id), else_=None))).label("disposed_batches"),
        func.count(distinct(case((ReinspectionRecord.id != None, Batch.id), else_=None))).label("reinspected_batches"),
        func.count(distinct(case((Batch.status == BatchStatus.releasable, Batch.id), else_=None))).label("released_batches"),
        func.count(distinct(case((Batch.status == BatchStatus.scrapped, Batch.id), else_=None))).label("scrapped_batches"),
    ).join(Batch, Batch.team_id == Team.id) \
     .outerjoin(DisposalRecord, DisposalRecord.batch_id == Batch.id) \
     .outerjoin(ReinspectionRecord, ReinspectionRecord.batch_id == Batch.id)

    if start_date:
        q = q.filter(Batch.created_at >= start_date)
    if end_date:
        q = q.filter(Batch.created_at <= end_date)

    q = q.group_by(Team.id).order_by(Team.id)
    rows = q.all()
    result = []
    for r in rows:
        total = r.total_batches or 0
        result.append({
            "team_id": r.team_id,
            "team_name": r.team_name,
            "total_batches": total,
            "disposed_batches": r.disposed_batches or 0,
            "reinspected_batches": r.reinspected_batches or 0,
            "released_batches": r.released_batches or 0,
            "scrapped_batches": r.scrapped_batches or 0,
        })
    return {"teams": result}
