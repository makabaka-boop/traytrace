from __future__ import annotations

from datetime import datetime, timedelta
from typing import Iterable

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from .config import settings
from .models import (
    Alert,
    AlertStatus,
    AnomalySeverity,
    AnomalyType,
    Batch,
    BatchAnomaly,
    BatchStatus,
    Standard,
)


def _active_standard(db: Session, dish_type_id: int) -> Standard:
    stmt = select(Standard).where(
        Standard.dish_type_id == dish_type_id,
        Standard.is_active.is_(True),
    )
    std = db.scalars(stmt).first()
    if std is not None:
        return std
    stmt = select(Standard).where(
        Standard.dish_type_id.is_(None),
        Standard.is_active.is_(True),
    )
    std = db.scalars(stmt).first()
    if std is not None:
        return std
    return Standard(
        name="__fallback__",
        dish_type_id=None,
        min_disinfection_seconds=settings.DEFAULT_MIN_DISINFECTION_SECONDS,
        breakage_ratio_threshold=settings.DEFAULT_BREAKAGE_RATIO_THRESHOLD,
        cleanliness_min_score=settings.DEFAULT_CLEANLINESS_MIN_SCORE,
        anomaly_cluster_hours=settings.DEFAULT_ANOMALY_CLUSTER_HOURS,
        anomaly_cluster_threshold=settings.DEFAULT_ANOMALY_CLUSTER_THRESHOLD,
        team_timeout_seconds=settings.DEFAULT_TEAM_TIMEOUT_SECONDS,
        is_active=True,
    )


def _add_anomaly(
    db: Session,
    batch: Batch,
    atype: AnomalyType,
    severity: AnomalySeverity,
    description: str,
) -> BatchAnomaly:
    existing = db.scalars(
        select(BatchAnomaly).where(
            BatchAnomaly.batch_id == batch.id,
            BatchAnomaly.anomaly_type == atype,
            BatchAnomaly.resolved.is_(False),
        )
    ).first()
    if existing is not None:
        existing.description = description
        existing.severity = severity
        existing.detected_at = datetime.utcnow()
        _ensure_alert(db, batch, existing)
        return existing
    a = BatchAnomaly(
        anomaly_type=atype,
        severity=severity,
        description=description,
    )
    batch.anomalies.append(a)
    db.add(a)
    db.flush()
    _ensure_alert(db, batch, a)
    return a


def _ensure_alert(db: Session, batch: Batch, anomaly: BatchAnomaly) -> None:
    existing_alert = db.scalars(
        select(Alert).where(
            Alert.batch_id == batch.id,
            Alert.anomaly_type == anomaly.anomaly_type,
            Alert.status != AlertStatus.resolved,
        )
    ).first()
    if existing_alert is not None:
        existing_alert.severity = anomaly.severity
        existing_alert.message = anomaly.description
        return
    alert = Alert(
        batch_id=batch.id,
        anomaly_id=anomaly.id,
        anomaly_type=anomaly.anomaly_type,
        severity=anomaly.severity,
        status=AlertStatus.pending,
        assigned_team_id=batch.team_id,
        message=anomaly.description,
    )
    db.add(alert)
    db.flush()


def _has_unresolved(batch: Batch, atype: AnomalyType) -> bool:
    return any(a.anomaly_type == atype and not a.resolved for a in batch.anomalies)


def evaluate_after_submit(db: Session, batch: Batch) -> list[BatchAnomaly]:
    std = _active_standard(db, batch.dish_type_id)
    detected: list[BatchAnomaly] = []

    if batch.cleaning_start_time and batch.disinfection_finish_time:
        duration = (batch.disinfection_finish_time - batch.cleaning_start_time).total_seconds()
        if duration < std.min_disinfection_seconds:
            detected.append(
                _add_anomaly(
                    db,
                    batch,
                    AnomalyType.disinfection_short,
                    AnomalySeverity.high,
                    f"消毒时长 {int(duration)} 秒低于标准 {std.min_disinfection_seconds} 秒",
                )
            )
        else:
            _resolve_type(db, batch, AnomalyType.disinfection_short)

    if batch.quantity and batch.broken_count is not None:
        ratio = batch.broken_count / batch.quantity if batch.quantity > 0 else 0.0
        if ratio > std.breakage_ratio_threshold:
            detected.append(
                _add_anomaly(
                    db,
                    batch,
                    AnomalyType.breakage_high,
                    AnomalySeverity.medium if ratio < std.breakage_ratio_threshold * 2 else AnomalySeverity.high,
                    f"破损比例 {ratio:.2%} 高于阈值 {std.breakage_ratio_threshold:.2%} (破损 {batch.broken_count}/{batch.quantity})",
                )
            )
        else:
            _resolve_type(db, batch, AnomalyType.breakage_high)

    if batch.cleaning_start_time and batch.kitchen_submit_time:
        elapsed = (batch.kitchen_submit_time - batch.cleaning_start_time).total_seconds()
        if elapsed > std.team_timeout_seconds:
            detected.append(
                _add_anomaly(
                    db,
                    batch,
                    AnomalyType.team_timeout,
                    AnomalySeverity.medium,
                    f"班组处理耗时 {int(elapsed)} 秒超过阈值 {std.team_timeout_seconds} 秒",
                )
            )
        else:
            _resolve_type(db, batch, AnomalyType.team_timeout)

    cluster = _evaluate_cluster(db, batch, std)
    if cluster is not None:
        detected.append(cluster)

    return detected


def evaluate_after_inspect(db: Session, batch: Batch) -> list[BatchAnomaly]:
    std = _active_standard(db, batch.dish_type_id)
    detected: list[BatchAnomaly] = []

    if batch.cleanliness_score is not None and batch.cleanliness_score < std.cleanliness_min_score:
        detected.append(
            _add_anomaly(
                db,
                batch,
                AnomalyType.missing_conclusion,
                AnomalySeverity.high,
                f"洁净度评分 {batch.cleanliness_score} 低于合格分 {std.cleanliness_min_score}",
            )
        )
    elif batch.release_decision is True:
        _resolve_type(db, batch, AnomalyType.missing_conclusion)

    if batch.inspect_time and batch.kitchen_submit_time:
        wait = (batch.inspect_time - batch.kitchen_submit_time).total_seconds()
        if wait > std.team_timeout_seconds:
            detected.append(
                _add_anomaly(
                    db,
                    batch,
                    AnomalyType.team_timeout,
                    AnomalySeverity.medium,
                    f"抽检复核等待 {int(wait)} 秒超过处理时限 {std.team_timeout_seconds} 秒",
                )
            )
        else:
            _resolve_type(db, batch, AnomalyType.team_timeout)

    cluster = _evaluate_cluster(db, batch, std)
    if cluster is not None:
        detected.append(cluster)

    return detected


def run_time_based_checks(db: Session) -> list[BatchAnomaly]:
    now = datetime.utcnow()
    detected: list[BatchAnomaly] = []
    stmt = select(Batch).where(
        Batch.status.in_(
            [BatchStatus.cleaning, BatchStatus.pending_inspection, BatchStatus.pending_cleaning]
        )
    )
    for b in db.scalars(stmt):
        std = _active_standard(db, b.dish_type_id)
        if b.status == BatchStatus.pending_inspection and b.kitchen_submit_time:
            wait = (now - b.kitchen_submit_time).total_seconds()
            if wait > std.team_timeout_seconds and not _has_unresolved(b, AnomalyType.missing_conclusion):
                detected.append(
                    _add_anomaly(
                        db,
                        b,
                        AnomalyType.missing_conclusion,
                        AnomalySeverity.medium,
                        f"待抽检已 {int(wait)} 秒未出结论，超过时限 {std.team_timeout_seconds} 秒",
                    )
                )
        if b.status == BatchStatus.cleaning and b.cleaning_start_time and not b.kitchen_submit_time:
            elapsed = (now - b.cleaning_start_time).total_seconds()
            if elapsed > std.team_timeout_seconds and not _has_unresolved(b, AnomalyType.team_timeout):
                detected.append(
                    _add_anomaly(
                        db,
                        b,
                        AnomalyType.team_timeout,
                        AnomalySeverity.medium,
                        f"班组处理已 {int(elapsed)} 秒未提交，超过时限 {std.team_timeout_seconds} 秒",
                    )
                )
        recompute_status(b)
    db.flush()
    return detected


def _evaluate_cluster(db: Session, batch: Batch, std: Standard) -> BatchAnomaly | None:
    window_start = datetime.utcnow() - timedelta(hours=std.anomaly_cluster_hours)
    stmt = (
        select(func.count(func.distinct(Batch.id)))
        .join(BatchAnomaly, BatchAnomaly.batch_id == Batch.id)
        .where(
            Batch.dish_type_id == batch.dish_type_id,
            BatchAnomaly.detected_at >= window_start,
            BatchAnomaly.resolved.is_(False),
        )
    )
    count = db.scalars(stmt).first() or 0
    if count >= std.anomaly_cluster_threshold and _batch_has_unresolved(batch):
        return _add_anomaly(
            db,
            batch,
            AnomalyType.anomaly_cluster,
            AnomalySeverity.high,
            f"近 {std.anomaly_cluster_hours} 小时内同类型餐盘已出现 {count} 个异常批次(阈值 {std.anomaly_cluster_threshold})",
        )
    return None


def _batch_has_unresolved(batch: Batch) -> bool:
    return any(not a.resolved for a in batch.anomalies)


def _resolve_type(db: Session, batch: Batch, atype: AnomalyType) -> None:
    now = datetime.utcnow()
    for a in batch.anomalies:
        if a.anomaly_type == atype and not a.resolved:
            a.resolved = True
            a.resolved_at = now
    for al in batch.alerts:
        if al.anomaly_type == atype and al.status != AlertStatus.resolved:
            al.status = AlertStatus.resolved
            al.resolved_at = now
            al.resolution_note = (al.resolution_note or "") + "[自动解除] 异常已消除"


def recompute_status(batch: Batch) -> None:
    if batch.status == BatchStatus.suspended:
        return
    unresolved = [a for a in batch.anomalies if not a.resolved]
    if any(a.severity == AnomalySeverity.high for a in unresolved):
        if batch.status in (
            BatchStatus.pending_cleaning,
            BatchStatus.cleaning,
            BatchStatus.pending_inspection,
            BatchStatus.exception_hold,
            BatchStatus.releasable,
        ):
            batch.status = BatchStatus.exception_hold
