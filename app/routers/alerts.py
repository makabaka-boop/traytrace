"""Alert (待处理提醒) endpoints."""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import config
from app.database import get_db
from app.deps import get_current_user
from app.models import Alert, User
from app.schemas import AlertOut
from app.serializers import serialize_alert

router = APIRouter(prefix="/api/alerts", tags=["提醒"])


@router.get("", response_model=list[AlertOut], summary="提醒列表(后厨仅本班组, 管理员可全量筛选)")
def list_alerts(
    crew_id: Optional[int] = Query(None, description="班组(仅管理员)"),
    problem_type: Optional[str] = Query(None, description="问题类型"),
    status_: Optional[str] = Query(None, alias="status", description="提醒状态 open/resolved"),
    date_from: Optional[datetime] = Query(None, description="生成起始时间"),
    date_to: Optional[datetime] = Query(None, description="生成截止时间"),
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if status_ is not None and status_ not in config.ALL_ALERT_STATUSES:
        raise HTTPException(status_code=422, detail=f"status 必须是 {config.ALL_ALERT_STATUSES} 之一")
    if problem_type is not None and problem_type not in config.ALL_PROBLEM_TYPES:
        raise HTTPException(status_code=422, detail=f"problem_type 必须是 {config.ALL_PROBLEM_TYPES} 之一")

    stmt = select(Alert)

    # 后厨人员只能查看和处理本班组提醒
    if current.role == config.ROLE_KITCHEN:
        stmt = stmt.where(Alert.crew_id == (current.crew_id or -1))
    elif current.role == config.ROLE_ADMIN:
        # 管理员可按班组筛选
        if crew_id is not None:
            stmt = stmt.where(Alert.crew_id == crew_id)
    # 抽检员默认可见全部, 也支持班组筛选
    elif crew_id is not None:
        stmt = stmt.where(Alert.crew_id == crew_id)

    if problem_type is not None:
        stmt = stmt.where(Alert.problem_type == problem_type)
    if status_ is not None:
        stmt = stmt.where(Alert.status == status_)
    if date_from is not None:
        stmt = stmt.where(Alert.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Alert.created_at <= date_to)

    stmt = stmt.order_by(Alert.status, Alert.created_at.desc())
    return [serialize_alert(a) for a in db.scalars(stmt).all()]
