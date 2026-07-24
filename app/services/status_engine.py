"""Status state machine + automatic anomaly detection.

The batch lifecycle:

    待清洗 pending_cleaning
        -> 清洗中 cleaning            (记录清洗开始时间)
        -> 待抽检 pending_inspection  (后厨提交)
        -> 可放行 releasable          (抽检通过并放行)
        -> 异常留置 exception_hold    (存在严重异常/抽检不通过)
    暂停使用 suspended  可由管理员在任意阶段设置, 恢复到 previous_status

`recompute_problems` re-runs all detection rules and refreshes the batch's
problems, then `recompute_status` derives the status from the data + problems.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.models import Alert, Batch, BatchProblem, BatchRule


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_active_rule(db: Session) -> Optional[BatchRule]:
    return db.scalars(
        select(BatchRule).where(BatchRule.is_active == True).order_by(BatchRule.id.desc())  # noqa: E712
    ).first()


def _resolve_thresholds(db: Session, batch: Batch) -> dict:
    rule = get_active_rule(db)
    if rule is not None:
        thresholds = {
            "min_disinfection_minutes": rule.min_disinfection_minutes,
            "max_breakage_ratio": rule.max_breakage_ratio,
            "min_inspection_ratio": rule.min_inspection_ratio,
            "crew_timeout_hours": rule.crew_timeout_hours,
        }
    else:
        thresholds = {
            "min_disinfection_minutes": 30,
            "max_breakage_ratio": 0.05,
            "min_inspection_ratio": 0.1,
            "crew_timeout_hours": config.DEFAULT_CREW_TIMEOUT_HOURS,
        }
    # per-crew timeout override
    if batch.crew is not None and batch.crew.handling_timeout_hours:
        thresholds["crew_timeout_hours"] = batch.crew.handling_timeout_hours
    return thresholds


def detect_problems(db: Session, batch: Batch) -> list[dict]:
    """Return a list of detected problem dicts for the batch (not persisted)."""
    problems: list[dict] = []
    th = _resolve_thresholds(db, batch)

    # A passing latest recheck means the batch has been disposed of and
    # re-verified as good; it supersedes the original data-derived anomalies.
    if batch.rechecks:
        latest = batch.rechecks[-1]
        if latest.result == config.RECHECK_PASS:
            return problems

    # 1) 消毒时长不足
    if batch.wash_start_time and batch.disinfection_complete_time:
        minutes = (
            batch.disinfection_complete_time - batch.wash_start_time
        ).total_seconds() / 60.0
        if minutes < th["min_disinfection_minutes"]:
            problems.append({
                "problem_type": config.PROBLEM_INSUFFICIENT_DISINFECTION,
                "detail": f"实际消毒 {minutes:.1f} 分钟, 低于标准 {th['min_disinfection_minutes']} 分钟",
                "is_severe": True,
            })

    # 2) 破损比例偏高
    if batch.batch_quantity and batch.batch_quantity > 0 and batch.breakage_quantity is not None:
        ratio = batch.breakage_quantity / batch.batch_quantity
        if ratio > th["max_breakage_ratio"]:
            problems.append({
                "problem_type": config.PROBLEM_HIGH_BREAKAGE,
                "detail": f"破损比例 {ratio:.1%}, 超过阈值 {th['max_breakage_ratio']:.1%}",
                "is_severe": True,
            })

    # 3) 抽检结论缺失: 已提交待抽检但超过一定时间仍无抽检结果, 或已录入放行/复核
    #    却缺少洁净度结论.
    if batch.submit_time is not None:
        # 抽检记录已开始 (recheck_time 或 released 有值) 但缺洁净度结果
        inspection_started = (
            batch.recheck_time is not None
            or batch.released is not None
            or batch.inspection_quantity is not None
        )
        if inspection_started and not batch.cleanliness_result:
            problems.append({
                "problem_type": config.PROBLEM_MISSING_INSPECTION,
                "detail": "已进入抽检环节但缺少洁净度结论",
                "is_severe": True,
            })

    # 4) 洁净度不合格也视为需留置 (归入破损/抽检问题, 用抽检结论缺失? -> 单独标记)
    if batch.cleanliness_result == config.CLEANLINESS_FAIL:
        problems.append({
            "problem_type": config.PROBLEM_MISSING_INSPECTION,
            "detail": "洁净度抽检不合格",
            "is_severe": True,
        })

    # 5) 同类型餐盘异常集中: 近窗口内同 plate_type 有异常的批次数量达到阈值
    window_start = _now() - timedelta(hours=config.CONCENTRATED_ANOMALY_WINDOW_HOURS)
    same_type_anomaly_batches = db.scalars(
        select(Batch.id)
        .join(BatchProblem, BatchProblem.batch_id == Batch.id)
        .where(
            Batch.plate_type_id == batch.plate_type_id,
            Batch.id != batch.id,
            Batch.created_at >= window_start,
        )
        .distinct()
    ).all()
    # include current batch if it currently has severe issues detected above
    current_has_anomaly = any(p["is_severe"] for p in problems)
    concentrated_count = len(set(same_type_anomaly_batches)) + (1 if current_has_anomaly else 0)
    if current_has_anomaly and concentrated_count >= config.CONCENTRATED_ANOMALY_COUNT:
        problems.append({
            "problem_type": config.PROBLEM_CONCENTRATED_ANOMALY,
            "detail": f"近 {config.CONCENTRATED_ANOMALY_WINDOW_HOURS} 小时同类型餐盘异常批次达 {concentrated_count} 个",
            "is_severe": False,
        })

    # 6) 班组处理超时: 已提交待抽检 (或异常留置) 超过班组允许时长仍未完成放行/复核
    if batch.submit_time is not None and batch.recheck_time is None:
        deadline = batch.submit_time + timedelta(hours=th["crew_timeout_hours"])
        if _now() > deadline:
            overdue_h = (_now() - deadline).total_seconds() / 3600.0
            problems.append({
                "problem_type": config.PROBLEM_CREW_TIMEOUT,
                "detail": f"提交后超过 {th['crew_timeout_hours']} 小时未处理, 已超时 {overdue_h:.1f} 小时",
                "is_severe": False,
            })

    return problems


def recompute_problems(db: Session, batch: Batch) -> list[BatchProblem]:
    """Re-run detection and refresh persisted problems for the batch."""
    # clear old
    for p in list(batch.problems):
        db.delete(p)
    db.flush()

    detected = detect_problems(db, batch)
    new_problems: list[BatchProblem] = []
    for d in detected:
        bp = BatchProblem(
            batch_id=batch.id,
            problem_type=d["problem_type"],
            detail=d.get("detail"),
            is_severe=d.get("is_severe", False),
            detected_at=_now(),
        )
        db.add(bp)
        new_problems.append(bp)
    db.flush()
    db.refresh(batch)
    return new_problems


def has_severe_problem(batch: Batch) -> bool:
    return any(p.is_severe for p in batch.problems)


def recompute_status(db: Session, batch: Batch) -> str:
    """Derive and persist the batch status from its data + problems.

    Does not override a manual suspension (suspended); that is managed by the
    admin resume/suspend endpoints explicitly.
    """
    if batch.status == config.STATUS_SUSPENDED:
        return batch.status

    severe = has_severe_problem(batch)

    # Already released & no severe -> releasable stays.
    if batch.released is True and not severe:
        batch.status = config.STATUS_RELEASABLE
    elif batch.submit_time is not None:
        # submitted -> awaiting or under inspection
        if severe:
            # severe anomalies force exception hold even after submission
            batch.status = config.STATUS_EXCEPTION_HOLD
        elif batch.recheck_time is not None and batch.released is False:
            # inspected but not released, no severe -> hold for handling
            batch.status = config.STATUS_EXCEPTION_HOLD
        else:
            batch.status = config.STATUS_PENDING_INSPECTION
    else:
        # not yet submitted -> cleaning lifecycle
        if severe:
            # even pre-submission severe issues (e.g. disinfection time) are held
            batch.status = config.STATUS_EXCEPTION_HOLD
        elif batch.wash_start_time is not None:
            batch.status = config.STATUS_CLEANING
        else:
            batch.status = config.STATUS_PENDING_CLEANING

    db.flush()
    return batch.status


def refresh_batch(db: Session, batch: Batch) -> Batch:
    """Recompute problems + status for a batch and flush."""
    recompute_problems(db, batch)
    recompute_status(db, batch)
    sync_alerts(db, batch)
    db.flush()
    return batch


def sync_alerts(db: Session, batch: Batch) -> None:
    """Reconcile pending alerts with the batch's current problems.

    - For each alertable problem currently present, ensure an open alert exists.
    - Any open alert whose problem is no longer present (resolved via disposition
      /re-inspection) or whose batch has been released/scrapped is closed.
    """
    current_open = db.scalars(
        select(Alert).where(
            Alert.batch_id == batch.id, Alert.status == config.ALERT_OPEN
        )
    ).all()
    open_by_type = {a.problem_type: a for a in current_open}

    # released batches should carry no pending alerts.
    if batch.released is True:
        active_problem_types: set[str] = set()
    else:
        active_problem_types = {
            p.problem_type
            for p in batch.problems
            if p.problem_type in config.ALERTABLE_PROBLEMS
        }

    # open new alerts
    for ptype in active_problem_types:
        if ptype not in open_by_type:
            problem = next((p for p in batch.problems if p.problem_type == ptype), None)
            db.add(Alert(
                batch_id=batch.id,
                crew_id=batch.crew_id,
                problem_type=ptype,
                message=(problem.detail if problem else config.PROBLEM_LABELS.get(ptype)),
                status=config.ALERT_OPEN,
                created_at=_now(),
            ))

    # resolve alerts no longer applicable
    for ptype, alert in open_by_type.items():
        if ptype not in active_problem_types:
            alert.status = config.ALERT_RESOLVED
            alert.resolved_at = _now()

    db.flush()
