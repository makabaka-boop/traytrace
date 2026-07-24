from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import (
    AlertStatus,
    AnomalySeverity,
    AnomalyType,
    BatchStatus,
    BreakageRecheck,
    DisposalAction,
    ReinspectionResult,
    UserRole,
)


# ---------- Auth ----------

class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: UserRole
    username: str
    display_name: str


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64, examples=["admin"])
    password: str = Field(..., min_length=4, max_length=128, examples=["admin123"])


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    role: UserRole
    display_name: str
    is_active: bool
    created_at: datetime


class UserCreate(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=4, max_length=128)
    role: UserRole
    display_name: str = Field(..., min_length=1, max_length=64)


# ---------- Generic ----------

class Message(BaseModel):
    message: str
    detail: Optional[str] = None


class Paginated(BaseModel):
    total: int
    items: list


# ---------- DishType ----------

class DishTypeIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=64, examples=["不锈钢餐盘"])
    code: str = Field(..., min_length=1, max_length=32, examples=["PLATE-01"])
    description: str = Field("", max_length=255)
    is_active: bool = True


class DishTypeOut(DishTypeIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


# ---------- CleaningLine ----------

class CleaningLineIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=64, examples=["1号清洗线"])
    code: str = Field(..., min_length=1, max_length=32, examples=["CL-01"])
    location: str = Field("", max_length=128)
    is_active: bool = True


class CleaningLineOut(CleaningLineIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


# ---------- Team ----------

class TeamIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=64, examples=["A班组"])
    leader: str = Field("", max_length=64)
    contact: str = Field("", max_length=64)
    is_active: bool = True


class TeamOut(TeamIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


# ---------- BatchNumberRule ----------

class BatchNumberRuleIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    prefix: str = Field("B", max_length=16)
    date_format: str = Field("%Y%m%d", max_length=32)
    sequence_padding: int = Field(4, ge=1, le=10)
    description: str = Field("", max_length=255)
    is_active: bool = True


class BatchNumberRuleOut(BatchNumberRuleIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime


# ---------- Standard ----------

class StandardIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    dish_type_id: Optional[int] = None
    min_disinfection_seconds: int = Field(1800, ge=0, description="最低消毒时长(秒)")
    breakage_ratio_threshold: float = Field(0.03, ge=0.0, le=1.0, description="破损比例阈值")
    cleanliness_min_score: int = Field(80, ge=0, le=100, description="洁净度合格分")
    anomaly_cluster_hours: int = Field(24, ge=1, description="异常集中统计窗口(小时)")
    anomaly_cluster_threshold: int = Field(3, ge=1, description="同类型异常集中阈值")
    team_timeout_seconds: int = Field(7200, ge=0, description="班组处理超时(秒)")
    is_active: bool = True


class StandardOut(StandardIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: datetime
    updated_at: datetime


# ---------- Batch ----------

class BatchCreate(BaseModel):
    batch_no: str = Field(..., min_length=1, max_length=64, description="批次编号")
    cleaning_line_id: int = Field(..., ge=1)
    dish_type_id: int = Field(..., ge=1)
    team_id: int = Field(..., ge=1)
    cleaning_start_time: Optional[datetime] = Field(None, description="清洗开始时间(空则取当前)")
    quantity: Optional[int] = Field(None, ge=0)
    exception_note: str = Field("", max_length=2000)


class BatchCleaningStart(BaseModel):
    cleaning_start_time: Optional[datetime] = Field(None, description="清洗开始时间(空则取当前)")


class BatchSubmit(BaseModel):
    disinfection_finish_time: datetime = Field(..., description="消毒完成时间")
    quantity: int = Field(..., ge=1, description="批次数量")
    broken_count: int = Field(0, ge=0, description="破损数量")
    exception_note: str = Field("", max_length=2000)
    submit_time: Optional[datetime] = Field(None, description="提交时间(空则取当前)")

    @field_validator("broken_count")
    @classmethod
    def _broken_le_qty(cls, v: int, info):
        return v


class BatchInspect(BaseModel):
    inspect_quantity: int = Field(..., ge=1, description="抽检数量")
    cleanliness_score: int = Field(..., ge=0, le=100, description="洁净度评分0-100")
    breakage_recheck: BreakageRecheck = Field(BreakageRecheck.pending, description="破损复核")
    release_decision: bool = Field(..., description="是否放行")
    handling_opinion: str = Field("", max_length=2000)
    inspect_time: Optional[datetime] = Field(None)

    @field_validator("inspect_quantity")
    @classmethod
    def _check_qty(cls, v: int, info):
        return v


class BatchSuspend(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500, description="暂停使用原因")


class AnomalyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    anomaly_type: AnomalyType
    severity: AnomalySeverity
    description: str
    detected_at: datetime
    resolved: bool
    resolved_at: Optional[datetime]


class AnomalyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    anomaly_type: AnomalyType
    severity: AnomalySeverity
    description: str
    detected_at: datetime
    resolved: bool
    resolved_at: Optional[datetime]


class DisposalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    batch_id: int
    action: DisposalAction
    team_confirmed: bool
    note: str
    handler_id: int
    handler_name: Optional[str] = None
    handled_at: datetime
    created_at: datetime


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    batch_id: int
    batch_no: Optional[str] = None
    anomaly_type: AnomalyType
    severity: AnomalySeverity
    status: AlertStatus
    assigned_team_id: int
    team_name: Optional[str] = None
    message: str
    created_at: datetime
    resolved_at: Optional[datetime]
    resolved_by_id: Optional[int]
    resolution_note: str


class ReinspectionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    batch_id: int
    disposal_id: int
    inspector_id: int
    inspector_name: Optional[str] = None
    result: ReinspectionResult
    score: Optional[int]
    note: str
    reinspected_at: datetime
    created_at: datetime


class BatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    batch_no: str
    cleaning_line_id: int
    dish_type_id: int
    team_id: int
    status: BatchStatus
    previous_status: Optional[str] = None
    cleaning_start_time: Optional[datetime]
    disinfection_finish_time: Optional[datetime]
    quantity: Optional[int]
    broken_count: Optional[int]
    breakage_ratio: Optional[float] = None
    exception_note: str
    kitchen_submit_time: Optional[datetime]
    kitchen_user_id: Optional[int]
    inspector_user_id: Optional[int]
    inspect_quantity: Optional[int]
    cleanliness_score: Optional[int]
    breakage_recheck: BreakageRecheck
    release_decision: Optional[bool]
    handling_opinion: str
    inspect_time: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    anomalies: list[AnomalyOut] = []
    disposals: list[DisposalOut] = []
    alerts: list[AlertOut] = []
    reinspections: list[ReinspectionOut] = []
    latest_reinspection_result: Optional[ReinspectionResult] = None
    disposal_count: int = 0


class BatchListOut(BaseModel):
    total: int
    items: list[BatchOut]


class BatchGenerateNo(BaseModel):
    prefix: Optional[str] = None
    rule_id: Optional[int] = None


class BatchGenerateNoOut(BaseModel):
    batch_no: str


# ---------- Stats ----------

class AnomalyRankingItem(BaseModel):
    batch_id: int
    batch_no: str
    cleaning_line: str
    dish_type: str
    team: str
    anomaly_count: int
    severities: dict[str, int]
    status: BatchStatus


class AnomalyRankingOut(BaseModel):
    items: list[AnomalyRankingItem]


class PendingInspectionItem(BaseModel):
    batch_id: int
    batch_no: str
    status: BatchStatus
    cleaning_line: str
    dish_type: str
    team: str
    kitchen_submit_time: datetime
    wait_seconds: int
    has_critical_anomaly: bool


class PendingInspectionOut(BaseModel):
    total: int
    items: list[PendingInspectionItem]


class LinePassRateItem(BaseModel):
    cleaning_line_id: int
    cleaning_line: str
    total: int
    releasable: int
    exception_hold: int
    suspended: int
    pass_rate: float


class LinePassRateOut(BaseModel):
    items: list[LinePassRateItem]


class DishTypeAnomalyItem(BaseModel):
    dish_type_id: int
    dish_type: str
    total_batches: int
    anomaly_batches: int
    anomaly_rate: float
    by_type: dict[str, int]


class DishTypeAnomalyOut(BaseModel):
    items: list[DishTypeAnomalyItem]


# ---------- Disposal ----------

class DisposalCreate(BaseModel):
    action: DisposalAction = Field(..., description="处置动作: rewash=复洗, redisinfect=重新消毒, scrap=报废")
    team_confirmed: bool = Field(False, description="责任班组是否已确认")
    note: str = Field(..., min_length=1, max_length=2000, description="处置说明")
    handled_at: Optional[datetime] = Field(None, description="处置时间(空则取当前)")


class DisposalConfirm(BaseModel):
    team_confirmed: bool = Field(True, description="班组确认")
    note: Optional[str] = Field(None, max_length=2000, description="班组确认备注")


# ---------- Alert ----------

class AlertListOut(BaseModel):
    total: int
    items: list[AlertOut]


class AlertResolve(BaseModel):
    resolution_note: str = Field(..., min_length=1, max_length=2000, description="处理说明")
    status: AlertStatus = Field(AlertStatus.resolved, description="处理状态")


# ---------- Reinspection ----------

class ReinspectionCreate(BaseModel):
    disposal_id: int = Field(..., ge=1, description="对应处置记录ID")
    result: ReinspectionResult = Field(..., description="复检结果: passed=通过, failed=不通过")
    score: Optional[int] = Field(None, ge=0, le=100, description="复检洁净度评分")
    note: str = Field("", max_length=2000, description="复检说明")
    reinspected_at: Optional[datetime] = None


# ---------- Extended Stats ----------

class DisposalStatItem(BaseModel):
    action: DisposalAction
    count: int


class TeamAlertStatItem(BaseModel):
    team_id: int
    team_name: str
    pending: int
    processing: int
    resolved: int
    total: int


class ExtendedStatsOut(BaseModel):
    disposal_stats: list[DisposalStatItem]
    team_alert_stats: list[TeamAlertStatItem]
    reinspection_pass_rate: float
    total_disposals: int
    total_reinspections: int
    total_alerts: int
