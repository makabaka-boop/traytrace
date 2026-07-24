from __future__ import annotations

import enum
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


class UserRole(str, enum.Enum):
    admin = "admin"
    kitchen = "kitchen"
    inspector = "inspector"


class BatchStatus(str, enum.Enum):
    pending_cleaning = "pending_cleaning"
    cleaning = "cleaning"
    pending_inspection = "pending_inspection"
    exception_hold = "exception_hold"
    releasable = "releasable"
    suspended = "suspended"


class BreakageRecheck(str, enum.Enum):
    pending = "pending"
    confirmed = "confirmed"
    rejected = "rejected"


class AnomalyType(str, enum.Enum):
    disinfection_short = "disinfection_short"
    breakage_high = "breakage_high"
    missing_conclusion = "missing_conclusion"
    anomaly_cluster = "anomaly_cluster"
    team_timeout = "team_timeout"


class AnomalySeverity(str, enum.Enum):
    low = "low"
    medium = "medium"
    high = "high"


class DisposalAction(str, enum.Enum):
    rewash = "rewash"
    redisinfect = "redisinfect"
    scrap = "scrap"


class AlertStatus(str, enum.Enum):
    pending = "pending"
    processing = "processing"
    resolved = "resolved"


class ReinspectionResult(str, enum.Enum):
    pending = "pending"
    passed = "passed"
    failed = "failed"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(64), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class DishType(Base):
    __tablename__ = "dish_types"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class CleaningLine(Base):
    __tablename__ = "cleaning_lines"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    location: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    leader: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    contact: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class BatchNumberRule(Base):
    __tablename__ = "batch_number_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    prefix: Mapped[str] = mapped_column(String(16), default="B", nullable=False)
    date_format: Mapped[str] = mapped_column(String(32), default="%Y%m%d", nullable=False)
    sequence_padding: Mapped[int] = mapped_column(Integer, default=4, nullable=False)
    description: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class Standard(Base):
    __tablename__ = "standards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    dish_type_id: Mapped[Optional[int]] = mapped_column(ForeignKey("dish_types.id"), nullable=True)
    min_disinfection_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    breakage_ratio_threshold: Mapped[float] = mapped_column(Float, nullable=False)
    cleanliness_min_score: Mapped[int] = mapped_column(Integer, nullable=False)
    anomaly_cluster_hours: Mapped[int] = mapped_column(Integer, nullable=False)
    anomaly_cluster_threshold: Mapped[int] = mapped_column(Integer, nullable=False)
    team_timeout_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    dish_type = relationship("DishType", foreign_keys=[dish_type_id])


class Batch(Base):
    __tablename__ = "batches"
    __table_args__ = (UniqueConstraint("cleaning_line_id", "batch_no", name="uq_line_batchno"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    cleaning_line_id: Mapped[int] = mapped_column(ForeignKey("cleaning_lines.id"), nullable=False, index=True)
    dish_type_id: Mapped[int] = mapped_column(ForeignKey("dish_types.id"), nullable=False, index=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False, index=True)

    status: Mapped[BatchStatus] = mapped_column(Enum(BatchStatus), default=BatchStatus.pending_cleaning, nullable=False, index=True)
    previous_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)

    cleaning_start_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    disinfection_finish_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    quantity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    broken_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    exception_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    kitchen_submit_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    kitchen_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)

    inspector_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    inspect_quantity: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cleanliness_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    breakage_recheck: Mapped[BreakageRecheck] = mapped_column(
        Enum(BreakageRecheck), default=BreakageRecheck.pending, nullable=False
    )
    release_decision: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    handling_opinion: Mapped[str] = mapped_column(Text, default="", nullable=False)
    inspect_time: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    cleaning_line = relationship("CleaningLine")
    dish_type = relationship("DishType")
    team = relationship("Team")
    kitchen_user = relationship("User", foreign_keys=[kitchen_user_id])
    inspector_user = relationship("User", foreign_keys=[inspector_user_id])
    anomalies = relationship("BatchAnomaly", back_populates="batch", cascade="all, delete-orphan")
    disposals = relationship("DisposalRecord", back_populates="batch", cascade="all, delete-orphan", order_by="DisposalRecord.handled_at")
    alerts = relationship("Alert", back_populates="batch", cascade="all, delete-orphan")
    reinspections = relationship("Reinspection", back_populates="batch", cascade="all, delete-orphan", order_by="Reinspection.reinspected_at")


class BatchAnomaly(Base):
    __tablename__ = "batch_anomalies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), nullable=False, index=True)
    anomaly_type: Mapped[AnomalyType] = mapped_column(Enum(AnomalyType), nullable=False, index=True)
    severity: Mapped[AnomalySeverity] = mapped_column(Enum(AnomalySeverity), default=AnomalySeverity.medium, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    batch = relationship("Batch", back_populates="anomalies")


class DisposalRecord(Base):
    __tablename__ = "disposals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), nullable=False, index=True)
    action: Mapped[DisposalAction] = mapped_column(Enum(DisposalAction), nullable=False)
    team_confirmed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    handler_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    handled_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    batch = relationship("Batch", back_populates="disposals")
    handler = relationship("User", foreign_keys=[handler_id])
    reinspections = relationship("Reinspection", back_populates="disposal", cascade="all, delete-orphan")


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), nullable=False, index=True)
    anomaly_id: Mapped[Optional[int]] = mapped_column(ForeignKey("batch_anomalies.id"), nullable=True)
    anomaly_type: Mapped[AnomalyType] = mapped_column(Enum(AnomalyType), nullable=False, index=True)
    severity: Mapped[AnomalySeverity] = mapped_column(Enum(AnomalySeverity), default=AnomalySeverity.medium, nullable=False)
    status: Mapped[AlertStatus] = mapped_column(Enum(AlertStatus), default=AlertStatus.pending, nullable=False, index=True)
    assigned_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), nullable=False, index=True)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    resolved_by_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    resolution_note: Mapped[str] = mapped_column(Text, default="", nullable=False)

    batch = relationship("Batch", back_populates="alerts")
    team = relationship("Team")
    resolved_by = relationship("User", foreign_keys=[resolved_by_id])


class Reinspection(Base):
    __tablename__ = "reinspections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"), nullable=False, index=True)
    disposal_id: Mapped[int] = mapped_column(ForeignKey("disposals.id"), nullable=False)
    inspector_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    result: Mapped[ReinspectionResult] = mapped_column(Enum(ReinspectionResult), default=ReinspectionResult.pending, nullable=False)
    score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reinspected_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)

    batch = relationship("Batch", back_populates="reinspections")
    disposal = relationship("DisposalRecord", back_populates="reinspections")
    inspector = relationship("User", foreign_keys=[inspector_id])
