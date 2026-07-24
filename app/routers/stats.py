from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import (
    AnomalySeverity,
    AnomalyType,
    Batch,
    BatchAnomaly,
    BatchStatus,
    CleaningLine,
    DishType,
)
from ..rules import run_time_based_checks
from ..schemas import (
    AnomalyRankingItem,
    AnomalyRankingOut,
    DishTypeAnomalyItem,
    DishTypeAnomalyOut,
    LinePassRateItem,
    LinePassRateOut,
)

router = APIRouter(prefix="/api/stats", tags=["统计"], dependencies=[Depends(get_current_user)])


@router.get("/anomaly-ranking", response_model=AnomalyRankingOut, summary="异常批次排行")
def anomaly_ranking(
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    limit: int = Query(20, ge=1, le=200),
    db: Session = Depends(get_db),
):
    run_time_based_checks(db)
    db.commit()

    conds = [BatchAnomaly.resolved.is_(False)]
    if start_date:
        conds.append(BatchAnomaly.detected_at >= start_date)
    if end_date:
        conds.append(BatchAnomaly.detected_at <= end_date)

    stmt = (
        select(
            BatchAnomaly.batch_id,
            func.count(BatchAnomaly.id).label("cnt"),
        )
        .where(and_(*conds))
        .group_by(BatchAnomaly.batch_id)
        .order_by(func.count(BatchAnomaly.id).desc())
        .limit(limit)
    )
    rows = db.execute(stmt).all()
    items: list[AnomalyRankingItem] = []
    for bid, cnt in rows:
        b = db.get(Batch, bid)
        if b is None:
            continue
        sev_counts: dict[str, int] = defaultdict(int)
        for a in b.anomalies:
            if not a.resolved:
                sev_counts[a.severity.value] += 1
        items.append(
            AnomalyRankingItem(
                batch_id=b.id,
                batch_no=b.batch_no,
                cleaning_line=b.cleaning_line.name if b.cleaning_line else str(b.cleaning_line_id),
                dish_type=b.dish_type.name if b.dish_type else str(b.dish_type_id),
                team=b.team.name if b.team else str(b.team_id),
                anomaly_count=int(cnt),
                severities=dict(sev_counts),
                status=b.status,
            )
        )
    return AnomalyRankingOut(items=items)


@router.get("/cleaning-line-pass-rate", response_model=LinePassRateOut, summary="清洗线合格率")
def line_pass_rate(
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    db: Session = Depends(get_db),
):
    conds = []
    if start_date:
        conds.append(Batch.created_at >= start_date)
    if end_date:
        conds.append(Batch.created_at <= end_date)

    stmt = select(Batch)
    if conds:
        stmt = stmt.where(and_(*conds))
    rows = list(db.scalars(stmt))

    by_line: dict[int, dict[str, int]] = defaultdict(lambda: {"total": 0, "releasable": 0, "exception_hold": 0, "suspended": 0})
    line_names: dict[int, str] = {}
    for b in rows:
        line_names[b.cleaning_line_id] = b.cleaning_line.name if b.cleaning_line else str(b.cleaning_line_id)
        s = by_line[b.cleaning_line_id]
        s["total"] += 1
        if b.status == BatchStatus.releasable:
            s["releasable"] += 1
        elif b.status == BatchStatus.exception_hold:
            s["exception_hold"] += 1
        elif b.status == BatchStatus.suspended:
            s["suspended"] += 1

    items: list[LinePassRateItem] = []
    for lid, s in by_line.items():
        rate = round(s["releasable"] / s["total"], 4) if s["total"] else 0.0
        items.append(
            LinePassRateItem(
                cleaning_line_id=lid,
                cleaning_line=line_names.get(lid, str(lid)),
                total=s["total"],
                releasable=s["releasable"],
                exception_hold=s["exception_hold"],
                suspended=s["suspended"],
                pass_rate=rate,
            )
        )
    items.sort(key=lambda x: x.pass_rate)
    return LinePassRateOut(items=items)


@router.get("/dish-type-anomaly-distribution", response_model=DishTypeAnomalyOut, summary="餐盘类型异常分布")
def dish_type_distribution(
    start_date: datetime | None = Query(None),
    end_date: datetime | None = Query(None),
    db: Session = Depends(get_db),
):
    bconds = []
    aconds = [BatchAnomaly.resolved.is_(False)]
    if start_date:
        bconds.append(Batch.created_at >= start_date)
        aconds.append(BatchAnomaly.detected_at >= start_date)
    if end_date:
        bconds.append(Batch.created_at <= end_date)
        aconds.append(BatchAnomaly.detected_at <= end_date)

    batches = list(db.scalars(select(Batch).where(and_(*bconds)) if bconds else select(Batch)))
    anomalies = list(db.scalars(select(BatchAnomaly).where(and_(*aconds))))

    by_dish_total: dict[int, int] = defaultdict(int)
    by_dish_anomaly_batches: dict[int, set] = defaultdict(set)
    by_dish_type_counts: dict[int, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    dish_names: dict[int, str] = {}

    for b in batches:
        by_dish_total[b.dish_type_id] += 1
        if b.dish_type:
            dish_names[b.dish_type_id] = b.dish_type.name

    for a in anomalies:
        b = db.get(Batch, a.batch_id)
        if b is None:
            continue
        if start_date and b.created_at < start_date:
            continue
        if end_date and b.created_at > end_date:
            continue
        by_dish_anomaly_batches[b.dish_type_id].add(b.id)
        by_dish_type_counts[b.dish_type_id][a.anomaly_type.value] += 1
        if b.dish_type:
            dish_names[b.dish_type_id] = b.dish_type.name

    items: list[DishTypeAnomalyItem] = []
    for did, total in by_dish_total.items():
        ab = len(by_dish_anomaly_batches.get(did, set()))
        rate = round(ab / total, 4) if total else 0.0
        items.append(
            DishTypeAnomalyItem(
                dish_type_id=did,
                dish_type=dish_names.get(did, str(did)),
                total_batches=total,
                anomaly_batches=ab,
                anomaly_rate=rate,
                by_type=dict(by_dish_type_counts.get(did, {})),
            )
        )
    items.sort(key=lambda x: x.anomaly_batches, reverse=True)
    return DishTypeAnomalyOut(items=items)
