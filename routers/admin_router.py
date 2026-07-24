from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from database import get_db
from deps import require_admin
from models import (
    Alert,
    AlertStatus,
    AnomalyType,
    BatchNumberRule,
    CleaningLine,
    PlateType,
    SystemConfig,
    Team,
    User,
)
from schemas import (
    BatchNumberRuleCreate,
    BatchNumberRuleResponse,
    CleaningLineCreate,
    CleaningLineResponse,
    PlateTypeCreate,
    PlateTypeResponse,
    SystemConfigCreate,
    SystemConfigResponse,
    TeamCreate,
    TeamResponse,
)

router = APIRouter(prefix="/api/admin", tags=["管理员接口"])


@router.post("/plate-types", response_model=PlateTypeResponse, summary="创建餐盘类型")
def create_plate_type(
    data: PlateTypeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    existing = db.query(PlateType).filter(PlateType.name == data.name).first()
    if existing:
        raise HTTPException(status_code=400, detail="餐盘类型名称已存在")
    obj = PlateType(name=data.name, description=data.description)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/plate-types", response_model=list[PlateTypeResponse], summary="获取餐盘类型列表")
def list_plate_types(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return db.query(PlateType).all()


@router.put("/plate-types/{pt_id}", response_model=PlateTypeResponse, summary="更新餐盘类型")
def update_plate_type(
    pt_id: int,
    data: PlateTypeCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    obj = db.query(PlateType).filter(PlateType.id == pt_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="餐盘类型不存在")
    if data.name != obj.name:
        existing = db.query(PlateType).filter(PlateType.name == data.name, PlateType.id != pt_id).first()
        if existing:
            raise HTTPException(status_code=400, detail="餐盘类型名称已存在")
    obj.name = data.name
    obj.description = data.description
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/plate-types/{pt_id}", summary="删除餐盘类型")
def delete_plate_type(
    pt_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    obj = db.query(PlateType).filter(PlateType.id == pt_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="餐盘类型不存在")
    db.delete(obj)
    db.commit()
    return {"message": "删除成功"}


@router.post("/cleaning-lines", response_model=CleaningLineResponse, summary="创建清洗线")
def create_cleaning_line(
    data: CleaningLineCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    existing = db.query(CleaningLine).filter(CleaningLine.name == data.name).first()
    if existing:
        raise HTTPException(status_code=400, detail="清洗线名称已存在")
    obj = CleaningLine(name=data.name, location=data.location)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/cleaning-lines", response_model=list[CleaningLineResponse], summary="获取清洗线列表")
def list_cleaning_lines(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return db.query(CleaningLine).all()


@router.put("/cleaning-lines/{cl_id}", response_model=CleaningLineResponse, summary="更新清洗线")
def update_cleaning_line(
    cl_id: int,
    data: CleaningLineCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    obj = db.query(CleaningLine).filter(CleaningLine.id == cl_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="清洗线不存在")
    if data.name != obj.name:
        existing = db.query(CleaningLine).filter(CleaningLine.name == data.name, CleaningLine.id != cl_id).first()
        if existing:
            raise HTTPException(status_code=400, detail="清洗线名称已存在")
    obj.name = data.name
    obj.location = data.location
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/cleaning-lines/{cl_id}", summary="删除清洗线")
def delete_cleaning_line(
    cl_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    obj = db.query(CleaningLine).filter(CleaningLine.id == cl_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="清洗线不存在")
    db.delete(obj)
    db.commit()
    return {"message": "删除成功"}


@router.post("/teams", response_model=TeamResponse, summary="创建责任班组")
def create_team(
    data: TeamCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    existing = db.query(Team).filter(Team.name == data.name).first()
    if existing:
        raise HTTPException(status_code=400, detail="班组名称已存在")
    obj = Team(name=data.name, leader=data.leader, contact=data.contact)
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/teams", response_model=list[TeamResponse], summary="获取班组列表")
def list_teams(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return db.query(Team).all()


@router.put("/teams/{team_id}", response_model=TeamResponse, summary="更新班组")
def update_team(
    team_id: int,
    data: TeamCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    obj = db.query(Team).filter(Team.id == team_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="班组不存在")
    if data.name != obj.name:
        existing = db.query(Team).filter(Team.name == data.name, Team.id != team_id).first()
        if existing:
            raise HTTPException(status_code=400, detail="班组名称已存在")
    obj.name = data.name
    obj.leader = data.leader
    obj.contact = data.contact
    db.commit()
    db.refresh(obj)
    return obj


@router.delete("/teams/{team_id}", summary="删除班组")
def delete_team(
    team_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    obj = db.query(Team).filter(Team.id == team_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="班组不存在")
    db.delete(obj)
    db.commit()
    return {"message": "删除成功"}


@router.post("/configs", response_model=SystemConfigResponse, summary="设置系统配置参数")
def set_config(
    data: SystemConfigCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    obj = db.query(SystemConfig).filter(SystemConfig.key == data.key).first()
    if obj:
        obj.value = data.value
        obj.description = data.description
    else:
        obj = SystemConfig(key=data.key, value=data.value, description=data.description)
        db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/configs", response_model=list[SystemConfigResponse], summary="获取所有系统配置")
def list_configs(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return db.query(SystemConfig).all()


@router.put("/configs/{config_id}", response_model=SystemConfigResponse, summary="更新系统配置")
def update_config(
    config_id: int,
    data: SystemConfigCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    obj = db.query(SystemConfig).filter(SystemConfig.id == config_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="配置不存在")
    if data.key != obj.key:
        existing = db.query(SystemConfig).filter(SystemConfig.key == data.key, SystemConfig.id != config_id).first()
        if existing:
            raise HTTPException(status_code=400, detail="配置键名已存在")
    obj.key = data.key
    obj.value = data.value
    obj.description = data.description
    db.commit()
    db.refresh(obj)
    return obj


@router.post("/batch-rules", response_model=BatchNumberRuleResponse, summary="创建批次编号规则")
def create_batch_rule(
    data: BatchNumberRuleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    obj = BatchNumberRule(
        prefix=data.prefix,
        date_format=data.date_format,
        sequence_length=data.sequence_length,
        description=data.description,
    )
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/batch-rules", response_model=list[BatchNumberRuleResponse], summary="获取批次编号规则列表")
def list_batch_rules(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    return db.query(BatchNumberRule).all()


@router.put("/batch-rules/{rule_id}", response_model=BatchNumberRuleResponse, summary="更新批次编号规则")
def update_batch_rule(
    rule_id: int,
    data: BatchNumberRuleCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    obj = db.query(BatchNumberRule).filter(BatchNumberRule.id == rule_id).first()
    if not obj:
        raise HTTPException(status_code=404, detail="规则不存在")
    obj.prefix = data.prefix
    obj.date_format = data.date_format
    obj.sequence_length = data.sequence_length
    obj.description = data.description
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/alerts", summary="查询全部提醒（管理员可按班组/问题类型/状态/日期筛选）")
def list_all_alerts(
    team_id: Optional[int] = None,
    status_filter: Optional[AlertStatus] = Query(None, alias="status"),
    anomaly_type: Optional[AnomalyType] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    q = db.query(Alert)
    if team_id:
        q = q.filter(Alert.team_id == team_id)
    if status_filter:
        q = q.filter(Alert.status == status_filter)
    if anomaly_type:
        q = q.filter(Alert.anomaly_type == anomaly_type)
    if start_date:
        q = q.filter(Alert.created_at >= start_date)
    if end_date:
        q = q.filter(Alert.created_at <= end_date)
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


@router.put("/alerts/{alert_id}/resolve", summary="管理员手动解决提醒")
def resolve_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_admin),
):
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=404, detail="提醒不存在")
    alert.status = AlertStatus.resolved
    alert.resolved_at = datetime.utcnow()
    db.commit()
    return {"id": alert.id, "status": alert.status.value}
