from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .models import (
    BatchNumberRule,
    CleaningLine,
    DishType,
    Standard,
    Team,
    User,
    UserRole,
)
from .security import hash_password


def seed(db: Session) -> None:
    def has(model) -> bool:
        return db.scalars(select(model).limit(1)).first() is not None

    if not has(User):
        db.add_all(
            [
                User(username="admin", password_hash=hash_password("admin123"), role=UserRole.admin, display_name="系统管理员"),
                User(username="kitchen", password_hash=hash_password("kitchen123"), role=UserRole.kitchen, display_name="后厨组长"),
                User(username="inspector", password_hash=hash_password("inspector123"), role=UserRole.inspector, display_name="抽检员"),
            ]
        )
    if not has(DishType):
        db.add_all(
            [
                DishType(name="不锈钢餐盘", code="PLATE-SS", description="主餐盘"),
                DishType(name="汤碗", code="BOWL", description="汤碗"),
                DishType(name="筷子", code="CHOPSTICK", description="筷子"),
                DishType(name="汤勺", code="SPOON", description="汤勺"),
            ]
        )
    if not has(CleaningLine):
        db.add_all(
            [
                CleaningLine(name="1号清洗线", code="CL-01", location="清洗车间A区"),
                CleaningLine(name="2号清洗线", code="CL-02", location="清洗车间B区"),
            ]
        )
    if not has(Team):
        db.add_all(
            [
                Team(name="A班组", leader="张三", contact="13800000001"),
                Team(name="B班组", leader="李四", contact="13800000002"),
            ]
        )
    if not has(BatchNumberRule):
        db.add(BatchNumberRule(name="默认规则", prefix="B", date_format="%Y%m%d", sequence_padding=4, description="前缀+日期+4位序号"))
    if not has(Standard):
        db.add(
            Standard(
                name="默认通用标准",
                dish_type_id=None,
                min_disinfection_seconds=settings.DEFAULT_MIN_DISINFECTION_SECONDS,
                breakage_ratio_threshold=settings.DEFAULT_BREAKAGE_RATIO_THRESHOLD,
                cleanliness_min_score=settings.DEFAULT_CLEANLINESS_MIN_SCORE,
                anomaly_cluster_hours=settings.DEFAULT_ANOMALY_CLUSTER_HOURS,
                anomaly_cluster_threshold=settings.DEFAULT_ANOMALY_CLUSTER_THRESHOLD,
                team_timeout_seconds=settings.DEFAULT_TEAM_TIMEOUT_SECONDS,
            )
        )
    db.commit()
