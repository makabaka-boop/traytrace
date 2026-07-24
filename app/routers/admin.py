"""Admin configuration endpoints: users, plate types, wash lines, crews, rules."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.deps import require_admin
from app.models import Crew, PlateType, User, WashLine, BatchRule
from app.schemas import (
    BatchRuleCreate,
    BatchRuleOut,
    BatchRuleUpdate,
    CrewCreate,
    CrewOut,
    CrewUpdate,
    MessageOut,
    PlateTypeCreate,
    PlateTypeOut,
    PlateTypeUpdate,
    UserCreate,
    UserOut,
    WashLineCreate,
    WashLineOut,
    WashLineUpdate,
)
from app.security import hash_password

router = APIRouter(prefix="/api/admin", tags=["管理员配置"], dependencies=[Depends(require_admin)])


def _ensure_unique(db: Session, model, field: str, value, exclude_id: Optional[int] = None):
    """Raise 409 if another row already uses `value` on `field`."""
    if value is None:
        return
    col = getattr(model, field)
    stmt = select(model).where(col == value)
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    existing = db.scalars(stmt).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"{model.__name__} 的 {field}='{value}' 已存在",
        )


def _get_or_404(db: Session, model, obj_id: int):
    obj = db.get(model, obj_id)
    if obj is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{model.__name__} 不存在")
    return obj


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------
@router.post("/users", response_model=UserOut, status_code=201, summary="创建账号")
def create_user(payload: UserCreate, db: Session = Depends(get_db)):
    _ensure_unique(db, User, "username", payload.username)
    if payload.crew_id is not None:
        _get_or_404(db, Crew, payload.crew_id)
    user = User(
        username=payload.username,
        hashed_password=hash_password(payload.password),
        role=payload.role,
        full_name=payload.full_name,
        crew_id=payload.crew_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@router.get("/users", response_model=list[UserOut], summary="账号列表")
def list_users(db: Session = Depends(get_db)):
    return db.scalars(select(User).order_by(User.id)).all()


# ---------------------------------------------------------------------------
# Plate types 餐盘类型
# ---------------------------------------------------------------------------
@router.post("/plate-types", response_model=PlateTypeOut, status_code=201, summary="新增餐盘类型")
def create_plate_type(payload: PlateTypeCreate, db: Session = Depends(get_db)):
    _ensure_unique(db, PlateType, "name", payload.name)
    _ensure_unique(db, PlateType, "code", payload.code)
    obj = PlateType(**payload.model_dump())
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/plate-types", response_model=list[PlateTypeOut], summary="餐盘类型列表")
def list_plate_types(db: Session = Depends(get_db)):
    return db.scalars(select(PlateType).order_by(PlateType.id)).all()


@router.patch("/plate-types/{obj_id}", response_model=PlateTypeOut, summary="修改餐盘类型")
def update_plate_type(obj_id: int, payload: PlateTypeUpdate, db: Session = Depends(get_db)):
    obj = _get_or_404(db, PlateType, obj_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        _ensure_unique(db, PlateType, "name", data["name"], exclude_id=obj_id)
    if "code" in data:
        _ensure_unique(db, PlateType, "code", data["code"], exclude_id=obj_id)
    for k, v in data.items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj


# ---------------------------------------------------------------------------
# Wash lines 清洗线
# ---------------------------------------------------------------------------
@router.post("/wash-lines", response_model=WashLineOut, status_code=201, summary="新增清洗线")
def create_wash_line(payload: WashLineCreate, db: Session = Depends(get_db)):
    _ensure_unique(db, WashLine, "name", payload.name)
    _ensure_unique(db, WashLine, "code", payload.code)
    obj = WashLine(**payload.model_dump())
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/wash-lines", response_model=list[WashLineOut], summary="清洗线列表")
def list_wash_lines(db: Session = Depends(get_db)):
    return db.scalars(select(WashLine).order_by(WashLine.id)).all()


@router.patch("/wash-lines/{obj_id}", response_model=WashLineOut, summary="修改清洗线")
def update_wash_line(obj_id: int, payload: WashLineUpdate, db: Session = Depends(get_db)):
    obj = _get_or_404(db, WashLine, obj_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        _ensure_unique(db, WashLine, "name", data["name"], exclude_id=obj_id)
    if "code" in data:
        _ensure_unique(db, WashLine, "code", data["code"], exclude_id=obj_id)
    for k, v in data.items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj


# ---------------------------------------------------------------------------
# Crews 责任班组
# ---------------------------------------------------------------------------
@router.post("/crews", response_model=CrewOut, status_code=201, summary="新增责任班组")
def create_crew(payload: CrewCreate, db: Session = Depends(get_db)):
    _ensure_unique(db, Crew, "name", payload.name)
    _ensure_unique(db, Crew, "code", payload.code)
    obj = Crew(**payload.model_dump())
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/crews", response_model=list[CrewOut], summary="责任班组列表")
def list_crews(db: Session = Depends(get_db)):
    return db.scalars(select(Crew).order_by(Crew.id)).all()


@router.patch("/crews/{obj_id}", response_model=CrewOut, summary="修改责任班组")
def update_crew(obj_id: int, payload: CrewUpdate, db: Session = Depends(get_db)):
    obj = _get_or_404(db, Crew, obj_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        _ensure_unique(db, Crew, "name", data["name"], exclude_id=obj_id)
    if "code" in data:
        _ensure_unique(db, Crew, "code", data["code"], exclude_id=obj_id)
    for k, v in data.items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj


# ---------------------------------------------------------------------------
# Batch rules 批次编号规则 + 卫生标准阈值
# ---------------------------------------------------------------------------
@router.post("/batch-rules", response_model=BatchRuleOut, status_code=201, summary="新增批次规则/卫生标准")
def create_batch_rule(payload: BatchRuleCreate, db: Session = Depends(get_db)):
    _ensure_unique(db, BatchRule, "name", payload.name)
    obj = BatchRule(**payload.model_dump())
    db.add(obj)
    db.commit()
    db.refresh(obj)
    return obj


@router.get("/batch-rules", response_model=list[BatchRuleOut], summary="批次规则列表")
def list_batch_rules(db: Session = Depends(get_db)):
    return db.scalars(select(BatchRule).order_by(BatchRule.id)).all()


@router.patch("/batch-rules/{obj_id}", response_model=BatchRuleOut, summary="修改批次规则/卫生标准")
def update_batch_rule(obj_id: int, payload: BatchRuleUpdate, db: Session = Depends(get_db)):
    obj = _get_or_404(db, BatchRule, obj_id)
    data = payload.model_dump(exclude_unset=True)
    if "name" in data:
        _ensure_unique(db, BatchRule, "name", data["name"], exclude_id=obj_id)
    for k, v in data.items():
        setattr(obj, k, v)
    db.commit()
    db.refresh(obj)
    return obj
