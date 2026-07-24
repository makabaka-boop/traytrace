from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator

from models import (
    AlertStatus,
    AnomalyType,
    BatchStatus,
    CleanlinessResult,
    DisposalAction,
    ReinspectionResult,
    UserRole,
)


class Token(BaseModel):
    access_token: str
    token_type: str
    role: str
    real_name: str


class TokenData(BaseModel):
    username: Optional[str] = None
    role: Optional[str] = None


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6, max_length=50)
    real_name: str = Field(..., min_length=1, max_length=50)
    role: UserRole
    team_id: Optional[int] = None


class UserResponse(BaseModel):
    id: int
    username: str
    real_name: str
    role: UserRole
    team_id: Optional[int]
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class PlateTypeCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None


class PlateTypeResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class CleaningLineCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    location: Optional[str] = None


class CleaningLineResponse(BaseModel):
    id: int
    name: str
    location: Optional[str]
    is_active: bool
    created_at: datetime

    class Config:
        from_attributes = True


class TeamCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    leader: Optional[str] = None
    contact: Optional[str] = None


class TeamResponse(BaseModel):
    id: int
    name: str
    leader: Optional[str]
    contact: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class SystemConfigCreate(BaseModel):
    key: str = Field(..., min_length=1, max_length=100)
    value: str = Field(..., min_length=1, max_length=500)
    description: Optional[str] = None


class SystemConfigResponse(BaseModel):
    id: int
    key: str
    value: str
    description: Optional[str]
    updated_at: datetime

    class Config:
        from_attributes = True


class BatchNumberRuleCreate(BaseModel):
    prefix: str = Field(..., max_length=20)
    date_format: str = Field(default="%Y%m%d", max_length=20)
    sequence_length: int = Field(default=3, ge=1, le=10)
    description: Optional[str] = None


class BatchNumberRuleResponse(BaseModel):
    id: int
    prefix: str
    date_format: str
    sequence_length: int
    description: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class BatchCreate(BaseModel):
    batch_number: str = Field(..., min_length=1, max_length=50)
    cleaning_line_id: int = Field(..., gt=0)
    plate_type_id: int = Field(..., gt=0)
    team_id: int = Field(..., gt=0)


class BatchSubmitRequest(BaseModel):
    cleaning_start_time: datetime
    disinfection_end_time: datetime
    quantity: int = Field(..., gt=0)
    damaged_quantity: int = Field(..., ge=0)
    exception_note: Optional[str] = None

    @field_validator("damaged_quantity")
    @classmethod
    def damaged_not_exceed_quantity(cls, v, info):
        if "quantity" in info.data and v > info.data["quantity"]:
            raise ValueError("破损数量不能大于批次总数")
        return v

    @field_validator("disinfection_end_time")
    @classmethod
    def end_after_start(cls, v, info):
        if "cleaning_start_time" in info.data and v < info.data["cleaning_start_time"]:
            raise ValueError("消毒完成时间不能早于清洗开始时间")
        return v


class InspectionSubmitRequest(BaseModel):
    inspection_quantity: int = Field(..., gt=0)
    cleanliness_result: Optional[CleanlinessResult] = None
    damage_review: Optional[int] = Field(None, ge=0)
    released: Optional[bool] = None
    processing_opinion: Optional[str] = None


class InspectionResponse(BaseModel):
    id: int
    batch_id: int
    inspector_id: int
    inspection_quantity: int
    cleanliness_result: Optional[CleanlinessResult]
    damage_review: Optional[int]
    released: Optional[bool]
    processing_opinion: Optional[str]
    review_time: Optional[datetime]
    created_at: datetime

    class Config:
        from_attributes = True


class AnomalyRecordResponse(BaseModel):
    id: int
    batch_id: int
    anomaly_type: AnomalyType
    description: Optional[str]
    detected_at: datetime
    resolved: bool

    class Config:
        from_attributes = True


class DisposalSubmitRequest(BaseModel):
    action_type: DisposalAction
    team_confirmed: bool = False
    description: Optional[str] = Field(None, max_length=1000)


class DisposalRecordResponse(BaseModel):
    id: int
    batch_id: int
    action_type: DisposalAction
    team_confirmed: bool
    description: Optional[str]
    disposed_by: int
    disposer_name: Optional[str] = None
    disposed_at: datetime

    class Config:
        from_attributes = True


class ReinspectionSubmitRequest(BaseModel):
    result: ReinspectionResult
    inspection_quantity: int = Field(..., gt=0)
    cleanliness_result: Optional[CleanlinessResult] = None
    damage_review: Optional[int] = Field(None, ge=0)
    opinion: Optional[str] = Field(None, max_length=1000)


class ReinspectionRecordResponse(BaseModel):
    id: int
    batch_id: int
    inspector_id: int
    inspector_name: Optional[str] = None
    result: ReinspectionResult
    cleanliness_result: Optional[CleanlinessResult]
    damage_review: Optional[int]
    inspection_quantity: int
    opinion: Optional[str]
    reinspection_time: datetime

    class Config:
        from_attributes = True


class AlertResponse(BaseModel):
    id: int
    batch_id: int
    batch_number: Optional[str] = None
    anomaly_type: AnomalyType
    team_id: int
    team_name: Optional[str] = None
    message: str
    status: AlertStatus
    created_at: datetime
    acknowledged_at: Optional[datetime]
    resolved_at: Optional[datetime]

    class Config:
        from_attributes = True


class AlertListResponse(BaseModel):
    total: int
    items: List[AlertResponse]
    page: int
    page_size: int


class AlertAckRequest(BaseModel):
    pass


class BatchResponse(BaseModel):
    id: int
    batch_number: str
    cleaning_line_id: int
    cleaning_line_name: Optional[str] = None
    plate_type_id: int
    plate_type_name: Optional[str] = None
    team_id: int
    team_name: Optional[str] = None
    status: BatchStatus
    quantity: int
    damaged_quantity: int
    damage_ratio: Optional[float] = None
    cleaning_start_time: Optional[datetime]
    disinfection_end_time: Optional[datetime]
    disinfection_duration_minutes: Optional[float] = None
    exception_note: Optional[str]
    submitted_by: Optional[int]
    submitted_at: Optional[datetime]
    created_at: datetime
    updated_at: datetime
    inspection: Optional[InspectionResponse] = None
    anomalies: List[AnomalyRecordResponse] = []
    disposals: List[DisposalRecordResponse] = []
    reinspections: List[ReinspectionRecordResponse] = []
    alert_count: int = 0

    class Config:
        from_attributes = True


class BatchListResponse(BaseModel):
    total: int
    items: List[BatchResponse]
    page: int
    page_size: int


class BatchQueryParams(BaseModel):
    cleaning_line_id: Optional[int] = None
    plate_type_id: Optional[int] = None
    team_id: Optional[int] = None
    status: Optional[BatchStatus] = None
    anomaly_type: Optional[AnomalyType] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class AnomalyRankingItem(BaseModel):
    batch_id: int
    batch_number: str
    cleaning_line_name: str
    plate_type_name: str
    team_name: str
    anomaly_count: int
    anomaly_types: List[str]


class AnomalyRankingResponse(BaseModel):
    rankings: List[AnomalyRankingItem]


class PendingInspectionItem(BaseModel):
    batch_id: int
    batch_number: str
    cleaning_line_name: str
    plate_type_name: str
    team_name: str
    quantity: int
    damaged_quantity: int
    submitted_at: Optional[datetime]


class PendingInspectionResponse(BaseModel):
    total: int
    items: List[PendingInspectionItem]


class CleaningLinePassRate(BaseModel):
    cleaning_line_id: int
    cleaning_line_name: str
    total_batches: int
    passed_batches: int
    pass_rate: float


class CleaningLinePassRateResponse(BaseModel):
    lines: List[CleaningLinePassRate]


class PlateTypeAnomalyDistribution(BaseModel):
    plate_type_id: int
    plate_type_name: str
    total_batches: int
    anomaly_batches: int
    anomaly_rate: float
    anomaly_types: dict


class PlateTypeAnomalyDistributionResponse(BaseModel):
    distribution: List[PlateTypeAnomalyDistribution]


class StatusUpdateRequest(BaseModel):
    status: BatchStatus
