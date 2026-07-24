import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import relationship

from database import Base


class UserRole(str, enum.Enum):
    admin = "admin"
    kitchen = "kitchen"
    inspector = "inspector"


class BatchStatus(str, enum.Enum):
    pending_cleaning = "pending_cleaning"
    cleaning = "cleaning"
    pending_inspection = "pending_inspection"
    anomaly_hold = "anomaly_hold"
    disposed = "disposed"
    reinspection_pending = "reinspection_pending"
    releasable = "releasable"
    suspended = "suspended"
    scrapped = "scrapped"


class CleanlinessResult(str, enum.Enum):
    qualified = "qualified"
    unqualified = "unqualified"
    minor_issue = "minor_issue"


class DisposalAction(str, enum.Enum):
    re_wash = "re_wash"
    re_disinfect = "re_disinfect"
    scrap = "scrap"
    confirm = "confirm"


class AlertStatus(str, enum.Enum):
    pending = "pending"
    acknowledged = "acknowledged"
    resolved = "resolved"


class ReinspectionResult(str, enum.Enum):
    passed = "passed"
    failed = "failed"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    password_hash = Column(String(255), nullable=False)
    real_name = Column(String(50), nullable=False)
    role = Column(Enum(UserRole), nullable=False)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    team = relationship("Team", back_populates="members")


class PlateType(Base):
    __tablename__ = "plate_types"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class CleaningLine(Base):
    __tablename__ = "cleaning_lines"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    location = Column(String(200), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Team(Base):
    __tablename__ = "teams"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), unique=True, nullable=False)
    leader = Column(String(50), nullable=True)
    contact = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    members = relationship("User", back_populates="team")


class SystemConfig(Base):
    __tablename__ = "system_configs"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(100), unique=True, nullable=False)
    value = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class BatchNumberRule(Base):
    __tablename__ = "batch_number_rules"

    id = Column(Integer, primary_key=True, index=True)
    prefix = Column(String(20), nullable=False)
    date_format = Column(String(20), default="%Y%m%d")
    sequence_length = Column(Integer, default=3)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)


class Batch(Base):
    __tablename__ = "batches"

    id = Column(Integer, primary_key=True, index=True)
    batch_number = Column(String(50), index=True, nullable=False)
    cleaning_line_id = Column(Integer, ForeignKey("cleaning_lines.id"), nullable=False)
    plate_type_id = Column(Integer, ForeignKey("plate_types.id"), nullable=False)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    status = Column(Enum(BatchStatus), default=BatchStatus.pending_cleaning, nullable=False)
    quantity = Column(Integer, nullable=False, default=0)
    damaged_quantity = Column(Integer, nullable=False, default=0)
    cleaning_start_time = Column(DateTime, nullable=True)
    disinfection_end_time = Column(DateTime, nullable=True)
    exception_note = Column(Text, nullable=True)
    submitted_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    cleaning_line = relationship("CleaningLine")
    plate_type = relationship("PlateType")
    team = relationship("Team")
    submitter = relationship("User", foreign_keys=[submitted_by])
    inspection = relationship("Inspection", back_populates="batch", uselist=False)
    anomalies = relationship("AnomalyRecord", back_populates="batch")
    disposals = relationship("DisposalRecord", back_populates="batch")
    reinspections = relationship("ReinspectionRecord", back_populates="batch")
    alerts = relationship("Alert", back_populates="batch")


class Inspection(Base):
    __tablename__ = "inspections"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("batches.id"), unique=True, nullable=False)
    inspector_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    inspection_quantity = Column(Integer, nullable=False, default=0)
    cleanliness_result = Column(Enum(CleanlinessResult), nullable=True)
    damage_review = Column(Integer, nullable=True)
    released = Column(Boolean, nullable=True)
    processing_opinion = Column(Text, nullable=True)
    review_time = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    batch = relationship("Batch", back_populates="inspection")
    inspector = relationship("User")


class AnomalyType(str, enum.Enum):
    disinfection_insufficient = "disinfection_insufficient"
    damage_ratio_high = "damage_ratio_high"
    inspection_missing = "inspection_missing"
    plate_type_concentrated = "plate_type_concentrated"
    team_timeout = "team_timeout"
    inspection_unqualified = "inspection_unqualified"


class AnomalyRecord(Base):
    __tablename__ = "anomaly_records"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    anomaly_type = Column(Enum(AnomalyType), nullable=False)
    description = Column(Text, nullable=True)
    detected_at = Column(DateTime, default=datetime.utcnow)
    resolved = Column(Boolean, default=False)

    batch = relationship("Batch", back_populates="anomalies")


class DisposalRecord(Base):
    __tablename__ = "disposal_records"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    action_type = Column(Enum(DisposalAction), nullable=False)
    team_confirmed = Column(Boolean, default=False)
    description = Column(Text, nullable=True)
    disposed_by = Column(Integer, ForeignKey("users.id"), nullable=False)
    disposed_at = Column(DateTime, default=datetime.utcnow)

    batch = relationship("Batch", back_populates="disposals")
    disposer = relationship("User", foreign_keys=[disposed_by])


class ReinspectionRecord(Base):
    __tablename__ = "reinspection_records"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    inspector_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    result = Column(Enum(ReinspectionResult), nullable=False)
    cleanliness_result = Column(Enum(CleanlinessResult), nullable=True)
    damage_review = Column(Integer, nullable=True)
    inspection_quantity = Column(Integer, nullable=False, default=0)
    opinion = Column(Text, nullable=True)
    reinspection_time = Column(DateTime, default=datetime.utcnow)

    batch = relationship("Batch", back_populates="reinspections")
    inspector = relationship("User", foreign_keys=[inspector_id])


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    batch_id = Column(Integer, ForeignKey("batches.id"), nullable=False)
    anomaly_type = Column(Enum(AnomalyType), nullable=False)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False)
    message = Column(Text, nullable=False)
    status = Column(Enum(AlertStatus), default=AlertStatus.pending, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    acknowledged_at = Column(DateTime, nullable=True)
    resolved_at = Column(DateTime, nullable=True)

    batch = relationship("Batch", back_populates="alerts")
    team = relationship("Team")
