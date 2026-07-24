from datetime import datetime, timedelta
from typing import List

from sqlalchemy.orm import Session

from models import (
    Alert,
    AlertStatus,
    AnomalyRecord,
    AnomalyType,
    Batch,
    BatchStatus,
    CleanlinessResult,
    DisposalRecord,
    Inspection,
    ReinspectionRecord,
    SystemConfig,
)

ANOMALY_MESSAGES = {
    AnomalyType.disinfection_insufficient: "消毒时长不足，请尽快处置",
    AnomalyType.damage_ratio_high: "破损比例超标，请核实并处置",
    AnomalyType.inspection_missing: "批次待抽检超时，请提醒抽检员处理",
    AnomalyType.plate_type_concentrated: "同类型餐盘异常集中，请注意",
    AnomalyType.team_timeout: "班组处理超时，请尽快完成处置",
    AnomalyType.inspection_unqualified: "抽检不合格，请处置后复检",
}


def get_config_value(db: Session, key: str, default: str) -> str:
    config = db.query(SystemConfig).filter(SystemConfig.key == key).first()
    return config.value if config else default


def get_min_disinfection_minutes(db: Session) -> float:
    val = get_config_value(db, "min_disinfection_minutes", "30")
    try:
        return float(val)
    except (ValueError, TypeError):
        return 30.0


def get_damage_ratio_threshold(db: Session) -> float:
    val = get_config_value(db, "damage_ratio_threshold", "0.05")
    try:
        return float(val)
    except (ValueError, TypeError):
        return 0.05


def get_team_timeout_hours(db: Session) -> float:
    val = get_config_value(db, "team_timeout_hours", "4")
    try:
        return float(val)
    except (ValueError, TypeError):
        return 4.0


def get_concentrated_anomaly_threshold(db: Session) -> int:
    val = get_config_value(db, "concentrated_anomaly_threshold", "3")
    try:
        return int(val)
    except (ValueError, TypeError):
        return 3


def get_concentrated_anomaly_window_hours(db: Session) -> float:
    val = get_config_value(db, "concentrated_anomaly_window_hours", "24")
    try:
        return float(val)
    except (ValueError, TypeError):
        return 24.0


def _create_alert_if_needed(db: Session, batch: Batch, anomaly_type: AnomalyType, description: str):
    existing = db.query(Alert).filter(
        Alert.batch_id == batch.id,
        Alert.anomaly_type == anomaly_type,
        Alert.status != AlertStatus.resolved,
    ).first()
    if existing:
        return
    alert = Alert(
        batch_id=batch.id,
        anomaly_type=anomaly_type,
        team_id=batch.team_id,
        message=ANOMALY_MESSAGES.get(anomaly_type, description),
        status=AlertStatus.pending,
    )
    db.add(alert)


def _resolve_alerts_for_batch(db: Session, batch_id: int, anomaly_type: AnomalyType = None):
    q = db.query(Alert).filter(
        Alert.batch_id == batch_id,
        Alert.status != AlertStatus.resolved,
    )
    if anomaly_type:
        q = q.filter(Alert.anomaly_type == anomaly_type)
    alerts = q.all()
    for a in alerts:
        a.status = AlertStatus.resolved
        a.resolved_at = datetime.utcnow()


def detect_anomalies(db: Session, batch: Batch) -> List[AnomalyRecord]:
    anomalies: List[AnomalyRecord] = []
    existing_types = {a.anomaly_type for a in batch.anomalies if not a.resolved}

    if batch.disinfection_end_time and batch.cleaning_start_time:
        duration = (batch.disinfection_end_time - batch.cleaning_start_time).total_seconds() / 60.0
        min_duration = get_min_disinfection_minutes(db)
        if duration < min_duration:
            if AnomalyType.disinfection_insufficient not in existing_types:
                desc = f"消毒时长{duration:.1f}分钟，低于最低要求{min_duration}分钟"
                anomalies.append(AnomalyRecord(
                    batch_id=batch.id,
                    anomaly_type=AnomalyType.disinfection_insufficient,
                    description=desc,
                ))

    if batch.quantity > 0 and batch.damaged_quantity > 0:
        ratio = batch.damaged_quantity / batch.quantity
        threshold = get_damage_ratio_threshold(db)
        if ratio > threshold:
            if AnomalyType.damage_ratio_high not in existing_types:
                desc = f"破损比例{ratio:.2%}，高于阈值{threshold:.2%}"
                anomalies.append(AnomalyRecord(
                    batch_id=batch.id,
                    anomaly_type=AnomalyType.damage_ratio_high,
                    description=desc,
                ))

    if batch.status in (BatchStatus.pending_inspection, BatchStatus.anomaly_hold):
        if batch.submitted_at:
            timeout_hours = get_team_timeout_hours(db)
            elapsed = (datetime.utcnow() - batch.submitted_at).total_seconds() / 3600.0
            if elapsed > timeout_hours:
                if AnomalyType.team_timeout not in existing_types:
                    desc = f"批次提交后{elapsed:.1f}小时未完成抽检，超时阈值{timeout_hours}小时"
                    anomalies.append(AnomalyRecord(
                        batch_id=batch.id,
                        anomaly_type=AnomalyType.team_timeout,
                        description=desc,
                    ))

    inspection = batch.inspection
    if batch.status in (BatchStatus.pending_inspection, BatchStatus.anomaly_hold, BatchStatus.disposed):
        if inspection is None or inspection.cleanliness_result is None:
            if AnomalyType.inspection_missing not in existing_types:
                anomalies.append(AnomalyRecord(
                    batch_id=batch.id,
                    anomaly_type=AnomalyType.inspection_missing,
                    description="抽检结论缺失",
                ))

    if inspection and inspection.cleanliness_result == CleanlinessResult.unqualified:
        if AnomalyType.inspection_unqualified not in existing_types:
            anomalies.append(AnomalyRecord(
                batch_id=batch.id,
                anomaly_type=AnomalyType.inspection_unqualified,
                description="抽检洁净度结果为不合格",
            ))

    if batch.plate_type_id and batch.submitted_at:
        window_hours = get_concentrated_anomaly_window_hours(db)
        threshold_count = get_concentrated_anomaly_threshold(db)
        window_start = datetime.utcnow() - timedelta(hours=window_hours)
        recent_count = db.query(Batch).filter(
            Batch.plate_type_id == batch.plate_type_id,
            Batch.id != batch.id,
            Batch.submitted_at >= window_start,
            Batch.status.in_([BatchStatus.anomaly_hold, BatchStatus.suspended, BatchStatus.disposed]),
        ).count()
        if recent_count + 1 >= threshold_count:
            if AnomalyType.plate_type_concentrated not in existing_types:
                anomalies.append(AnomalyRecord(
                    batch_id=batch.id,
                    anomaly_type=AnomalyType.plate_type_concentrated,
                    description=f"近{window_hours}小时内该餐盘类型已出现{recent_count + 1}次异常（含本次），达到集中阈值{threshold_count}",
                ))

    return anomalies


def apply_anomalies_to_batch(db: Session, batch: Batch) -> Batch:
    new_anomalies = detect_anomalies(db, batch)
    has_critical_anomaly = False
    critical_types = {
        AnomalyType.disinfection_insufficient,
        AnomalyType.damage_ratio_high,
        AnomalyType.plate_type_concentrated,
        AnomalyType.inspection_unqualified,
    }
    for a in new_anomalies:
        db.add(a)
        db.flush()
        _create_alert_if_needed(db, batch, a.anomaly_type, a.description or "")
        if a.anomaly_type in critical_types:
            has_critical_anomaly = True

    if new_anomalies and has_critical_anomaly:
        if batch.status in (BatchStatus.pending_inspection, BatchStatus.releasable):
            batch.status = BatchStatus.anomaly_hold

    db.flush()
    return batch


def resolve_batch_anomalies_and_alerts(db: Session, batch_id: int):
    records = db.query(AnomalyRecord).filter(
        AnomalyRecord.batch_id == batch_id,
        AnomalyRecord.resolved == False,
    ).all()
    for r in records:
        r.resolved = True
    _resolve_alerts_for_batch(db, batch_id)
