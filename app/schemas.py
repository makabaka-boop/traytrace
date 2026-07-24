"""Pydantic v2 request/response schemas with structured validation."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import (
    ALL_PROBLEM_TYPES,
    ALL_ROLES,
    ALL_STATUSES,
    ALL_DISPOSITION_ACTIONS,
    ALL_RECHECK_RESULTS,
    CLEANLINESS_FAIL,
    CLEANLINESS_PASS,
)


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str
    expires_in: int = Field(description="有效期(秒)")


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)
    role: str = Field(description="admin/kitchen/inspector")
    full_name: Optional[str] = Field(default=None, max_length=64)
    crew_id: Optional[int] = Field(default=None, description="后厨人员所属班组")

    @field_validator("role")
    @classmethod
    def _role_valid(cls, v: str) -> str:
        if v not in ALL_ROLES:
            raise ValueError(f"role 必须是 {ALL_ROLES} 之一")
        return v


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    role: str
    full_name: Optional[str]
    crew_id: Optional[int]
    is_active: bool


# ---------------------------------------------------------------------------
# Plate type / wash line / crew  (shared shapes)
# ---------------------------------------------------------------------------
class PlateTypeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=32)
    description: Optional[str] = None


class PlateTypeUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    code: Optional[str] = Field(default=None, min_length=1, max_length=32)
    description: Optional[str] = None
    is_active: Optional[bool] = None


class PlateTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    code: str
    description: Optional[str]
    is_active: bool


class WashLineCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=32)
    location: Optional[str] = Field(default=None, max_length=128)


class WashLineUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    code: Optional[str] = Field(default=None, min_length=1, max_length=32)
    location: Optional[str] = Field(default=None, max_length=128)
    is_active: Optional[bool] = None


class WashLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    code: str
    location: Optional[str]
    is_active: bool


class CrewCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=32)
    leader: Optional[str] = Field(default=None, max_length=64)
    handling_timeout_hours: Optional[int] = Field(default=None, ge=1, le=168)


class CrewUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    code: Optional[str] = Field(default=None, min_length=1, max_length=32)
    leader: Optional[str] = Field(default=None, max_length=64)
    handling_timeout_hours: Optional[int] = Field(default=None, ge=1, le=168)
    is_active: Optional[bool] = None


class CrewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    code: str
    leader: Optional[str]
    handling_timeout_hours: Optional[int]
    is_active: bool


# ---------------------------------------------------------------------------
# Batch rule (numbering rule + hygiene thresholds)
# ---------------------------------------------------------------------------
class BatchRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    number_pattern: str = Field(
        min_length=1, max_length=255,
        description="批次编号正则, 例如 ^[A-Z]{2}-\\d{8}-\\d{3}$",
    )
    number_description: Optional[str] = None
    min_disinfection_minutes: int = Field(ge=1, le=1440, description="最低消毒时长(分钟)")
    min_inspection_ratio: float = Field(ge=0, le=1, description="洁净度抽检最低比例")
    max_breakage_ratio: float = Field(ge=0, le=1, description="破损比例阈值")
    crew_timeout_hours: int = Field(ge=1, le=168, description="班组处理超时(小时)")

    @field_validator("number_pattern")
    @classmethod
    def _pattern_valid(cls, v: str) -> str:
        import re

        try:
            re.compile(v)
        except re.error as exc:  # pragma: no cover - defensive
            raise ValueError(f"批次编号规则不是合法正则: {exc}") from exc
        return v


class BatchRuleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    number_pattern: Optional[str] = Field(default=None, min_length=1, max_length=255)
    number_description: Optional[str] = None
    min_disinfection_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    min_inspection_ratio: Optional[float] = Field(default=None, ge=0, le=1)
    max_breakage_ratio: Optional[float] = Field(default=None, ge=0, le=1)
    crew_timeout_hours: Optional[int] = Field(default=None, ge=1, le=168)
    is_active: Optional[bool] = None

    @field_validator("number_pattern")
    @classmethod
    def _pattern_valid(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        import re

        try:
            re.compile(v)
        except re.error as exc:  # pragma: no cover
            raise ValueError(f"批次编号规则不是合法正则: {exc}") from exc
        return v


class BatchRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    number_pattern: str
    number_description: Optional[str]
    min_disinfection_minutes: int
    min_inspection_ratio: float
    max_breakage_ratio: float
    crew_timeout_hours: int
    is_active: bool


# ---------------------------------------------------------------------------
# Batch  (kitchen + inspector)
# ---------------------------------------------------------------------------
class BatchCreate(BaseModel):
    """后厨人员建档并记录清洗/消毒信息."""

    batch_number: str = Field(min_length=1, max_length=64)
    wash_line_id: int
    plate_type_id: int
    crew_id: int = Field(description="责任班组")
    wash_start_time: Optional[datetime] = None
    disinfection_complete_time: Optional[datetime] = None
    batch_quantity: Optional[int] = Field(default=None, ge=0)
    breakage_quantity: Optional[int] = Field(default=None, ge=0)
    kitchen_exception_note: Optional[str] = None

    @field_validator("disinfection_complete_time")
    @classmethod
    def _disinfection_after_wash(cls, v, info):
        start = info.data.get("wash_start_time")
        if v is not None and start is not None and v < start:
            raise ValueError("消毒完成时间不能早于清洗开始时间")
        return v


class BatchKitchenUpdate(BaseModel):
    """后厨人员修改未提交批次."""

    wash_start_time: Optional[datetime] = None
    disinfection_complete_time: Optional[datetime] = None
    batch_quantity: Optional[int] = Field(default=None, ge=0)
    breakage_quantity: Optional[int] = Field(default=None, ge=0)
    kitchen_exception_note: Optional[str] = None
    plate_type_id: Optional[int] = None
    crew_id: Optional[int] = None


class BatchInspect(BaseModel):
    """抽检员记录抽检结果."""

    inspection_quantity: int = Field(ge=0, description="抽检数量")
    cleanliness_result: str = Field(description="洁净度结果 pass/fail")
    breakage_recheck_quantity: int = Field(ge=0, description="破损复核数量")
    released: bool = Field(description="是否放行")
    handling_opinion: Optional[str] = Field(default=None, description="处理意见")

    @field_validator("cleanliness_result")
    @classmethod
    def _cleanliness_valid(cls, v: str) -> str:
        if v not in (CLEANLINESS_PASS, CLEANLINESS_FAIL):
            raise ValueError(f"cleanliness_result 必须是 {CLEANLINESS_PASS}/{CLEANLINESS_FAIL}")
        return v


class ProblemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    problem_type: str
    problem_label: Optional[str] = None
    detail: Optional[str]
    is_severe: bool
    detected_at: datetime


# ---------------------------------------------------------------------------
# Disposition 处置留痕
# ---------------------------------------------------------------------------
class DispositionCreate(BaseModel):
    action: str = Field(description="复洗 rewash / 重新消毒 redisinfect / 报废 scrap / 责任班组确认 crew_confirm")
    note: Optional[str] = Field(default=None, description="处置说明")

    @field_validator("action")
    @classmethod
    def _action_valid(cls, v: str) -> str:
        if v not in ALL_DISPOSITION_ACTIONS:
            raise ValueError(f"action 必须是 {ALL_DISPOSITION_ACTIONS} 之一")
        return v


class DispositionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    batch_id: int
    action: str
    action_label: Optional[str] = None
    note: Optional[str]
    handled_by: int
    handled_by_name: Optional[str]
    handled_at: datetime


# ---------------------------------------------------------------------------
# Recheck 复检
# ---------------------------------------------------------------------------
class RecheckCreate(BaseModel):
    result: str = Field(description="复检结果 pass/fail")
    quantity: Optional[int] = Field(default=None, ge=0, description="复检数量")
    note: Optional[str] = Field(default=None, description="复检说明")

    @field_validator("result")
    @classmethod
    def _result_valid(cls, v: str) -> str:
        if v not in ALL_RECHECK_RESULTS:
            raise ValueError(f"result 必须是 {ALL_RECHECK_RESULTS} 之一")
        return v


class RecheckOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    batch_id: int
    result: str
    result_label: Optional[str] = None
    quantity: Optional[int]
    note: Optional[str]
    checked_by: int
    checked_by_name: Optional[str]
    checked_at: datetime


# ---------------------------------------------------------------------------
# Alert 提醒
# ---------------------------------------------------------------------------
class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    batch_id: int
    crew_id: int
    problem_type: str
    problem_label: Optional[str] = None
    message: Optional[str]
    status: str
    status_label: Optional[str] = None
    created_at: datetime
    resolved_at: Optional[datetime]


class BatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    batch_number: str
    wash_line_id: int
    plate_type_id: int
    crew_id: int
    status: str
    status_label: Optional[str] = None
    previous_status: Optional[str]
    wash_start_time: Optional[datetime]
    disinfection_complete_time: Optional[datetime]
    batch_quantity: Optional[int]
    breakage_quantity: Optional[int]
    kitchen_exception_note: Optional[str]
    submit_time: Optional[datetime]
    inspection_quantity: Optional[int]
    cleanliness_result: Optional[str]
    breakage_recheck_quantity: Optional[int]
    released: Optional[bool]
    handling_opinion: Optional[str]
    recheck_time: Optional[datetime]
    created_by: int
    created_at: datetime
    updated_at: datetime
    problems: list[ProblemOut] = []
    dispositions: list[DispositionOut] = []
    rechecks: list[RecheckOut] = []


class MessageOut(BaseModel):
    message: str
