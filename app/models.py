"""SQLAlchemy ORM models."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # admin/kitchen/inspector
    full_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # kitchen staff belong to a crew; used to scope access.
    crew_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("crews.id"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    crew: Mapped[Optional["Crew"]] = relationship(back_populates="users")


class PlateType(Base):
    """餐盘类型."""

    __tablename__ = "plate_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class WashLine(Base):
    """清洗线."""

    __tablename__ = "wash_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    location: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Crew(Base):
    """责任班组."""

    __tablename__ = "crews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    leader: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # per-crew override for handling timeout hours; falls back to standard.
    handling_timeout_hours: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    users: Mapped[list["User"]] = relationship(back_populates="crew")


class BatchRule(Base):
    """批次编号规则 + 卫生标准阈值 (单条全局标准)."""

    __tablename__ = "batch_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # 批次编号规则: 正则用于校验 batch_number 格式.
    number_pattern: Mapped[str] = mapped_column(String(255), nullable=False)
    number_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # 最低消毒时长 (分钟)
    min_disinfection_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    # 洁净度抽检标准: 最少抽检比例 (0-1)
    min_inspection_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.1)
    # 破损比例阈值 (0-1), 超过视为破损比例偏高
    max_breakage_ratio: Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    # 班组处理超时 (小时)
    crew_timeout_hours: Mapped[int] = mapped_column(Integer, nullable=False, default=12)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Batch(Base):
    """餐盘清洗/消毒/抽检批次档案."""

    __tablename__ = "batches"
    __table_args__ = (
        # 同一清洗线同一批次编号不可重复建档
        UniqueConstraint("wash_line_id", "batch_number", name="uq_washline_batchnumber"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_number: Mapped[str] = mapped_column(String(64), index=True, nullable=False)

    wash_line_id: Mapped[int] = mapped_column(ForeignKey("wash_lines.id"), nullable=False)
    plate_type_id: Mapped[int] = mapped_column(ForeignKey("plate_types.id"), nullable=False)
    crew_id: Mapped[int] = mapped_column(ForeignKey("crews.id"), nullable=False)

    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # 暂停前状态, 用于恢复
    previous_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    # --- 后厨人员填写 ---
    wash_start_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    disinfection_complete_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    batch_quantity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    breakage_quantity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    kitchen_exception_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    submit_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # --- 抽检员填写 ---
    inspection_quantity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cleanliness_result: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # pass/fail
    breakage_recheck_quantity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    released: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    handling_opinion: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recheck_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    wash_line: Mapped["WashLine"] = relationship()
    plate_type: Mapped["PlateType"] = relationship()
    crew: Mapped["Crew"] = relationship()
    problems: Mapped[list["BatchProblem"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan"
    )
    dispositions: Mapped[list["BatchDisposition"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan",
        order_by="BatchDisposition.id",
    )
    rechecks: Mapped[list["BatchRecheck"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan",
        order_by="BatchRecheck.id",
    )
    alerts: Mapped[list["Alert"]] = relationship(
        back_populates="batch", cascade="all, delete-orphan",
    )


class BatchProblem(Base):
    """批次上自动识别出的问题 (每次重算时刷新)."""

    __tablename__ = "batch_problems"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    problem_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_severe: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    batch: Mapped["Batch"] = relationship(back_populates="problems")


class BatchDisposition(Base):
    """异常留置批次的后续处置动作留痕."""

    __tablename__ = "batch_dispositions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # rewash / redisinfect / scrap / crew_confirm
    action: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # 处置说明
    handled_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)  # 处置人
    handled_by_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    handled_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())  # 处置时间

    batch: Mapped["Batch"] = relationship(back_populates="dispositions")


class BatchRecheck(Base):
    """抽检员对已处置批次发起的复检记录."""

    __tablename__ = "batch_rechecks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    result: Mapped[str] = mapped_column(String(16), nullable=False)  # pass/fail
    quantity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    checked_by: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    checked_by_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    batch: Mapped["Batch"] = relationship(back_populates="rechecks")


class Alert(Base):
    """待处理提醒: 由异常自动生成, 处置/放行后自动关闭.

    同一批次同一问题类型至多保留一条未关闭(open)提醒, 该约束由
    status_engine.sync_alerts 在代码层保证 (已关闭记录允许多条留档).
    """

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(
        ForeignKey("batches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    crew_id: Mapped[int] = mapped_column(ForeignKey("crews.id"), nullable=False, index=True)
    problem_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    batch: Mapped["Batch"] = relationship(back_populates="alerts")
