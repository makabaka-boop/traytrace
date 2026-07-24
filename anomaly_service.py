from datetime import datetime, timedelta
from typing import List

from sqlalchemy.orm import Session

from models import (
    AnomalyRecord,
    AnomalyType,
    Batch,
    BatchStatus,
    Inspection,
    SystemConfig,
)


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


def detect_anomalies(db: Session, batch: Batch) -> List[AnomalyRecord]:
    anomalies: List[AnomalyRecord] = []
    existing_types = {a.anomaly_type for a in batch.anomalies if not a.resolved}

    if batch.disinfection_end_time and batch.cleaning_start_time:
        duration = (batch.disinfection_end_time - batch.cleaning_start_time).total_seconds() / 60.0
        min_duration = get_min_disinfection_minutes(db)
        if duration < min_duration:
            if AnomalyType.disinfection_insufficient not in existing_types:
                anomalies.append(AnomalyRecord(
                    batch_id=batch.id,
                    anomaly_type=AnomalyType.disinfection_insufficient,
                    description=f"消毒时长{duration:.1f}分钟，低于最低要求{min_duration}分钟",
                ))

    if batch.quantity > 0 and batch.damaged_quantity > 0:
        ratio = batch.damaged_quantity / batch.quantity
        threshold = get_damage_ratio_threshold(db)
        if ratio > threshold:
            if AnomalyType.damage_ratio_high not in existing_types:
                anomalies.append(AnomalyRecord(
                    batch_id=batch.id,
                    anomaly_type=AnomalyType.damage_ratio_high,
                    description=f"破损比例{ratio:.2%}，高于阈值{threshold:.2%}",
                ))

    if batch.status == BatchStatus.pending_inspection and batch.submitted_at:
        timeout_hours = get_team_timeout_hours(db)
        elapsed = (datetime.utcnow() - batch.submitted_at).total_seconds() / 3600.0
        if elapsed > timeout_hours:
            if AnomalyType.team_timeout not in existing_types:
                anomalies.append(AnomalyRecord(
                    batch_id=batch.id,
                    anomaly_type=AnomalyType.team_timeout,
                    description=f"批次提交后{elapsed:.1f}小时未完成抽检，超时阈值{timeout_hours}小时",
                ))

    inspection = batch.inspection
    if batch.status in (BatchStatus.pending_inspection, BatchStatus.anomaly_hold):
        if inspection is None or inspection.cleanliness_result is None:
            if AnomalyType.inspection_missing not in existing_types:
                anomalies.append(AnomalyRecord(
                    batch_id=batch.id,
                    anomaly_type=AnomalyType.inspection_missing,
                    description="抽检结论缺失",
                ))

    if batch.plate_type_id and batch.submitted_at:
        window_hours = get_concentrated_anomaly_window_hours(db)
        threshold_count = get_concentrated_anomaly_threshold(db)
        window_start = datetime.utcnow() - timedelta(hours=window_hours)
        recent_count = db.query(Batch).filter(
            Batch.plate_type_id == batch.plate_type_id,
            Batch.id != batch.id,
            Batch.submitted_at >= window_start,
            Batch.status.in_([BatchStatus.anomaly_hold, BatchStatus.suspended]),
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
    for a in new_anomalies:
        db.add(a)
        if a.anomaly_type in (
            AnomalyType.disinfection_insufficient,
            AnomalyType.damage_ratio_high,
            AnomalyType.plate_type_concentrated,
        ):
            has_critical_anomaly = True

    if new_anomalies and has_critical_anomaly:
        if batch.status == BatchStatus.pending_inspection:
            batch.status = BatchStatus.anomaly_hold
    elif new_anomalies and batch.status == BatchStatus.pending_inspection:
        pass

    db.flush()
    return batch
