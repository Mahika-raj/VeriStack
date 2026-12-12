from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Identifier = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[a-z][a-z0-9_]{0,62}$")
]
EntityId = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_\-:.]{1,64}$")
]
VersionTag = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^v?[0-9A-Za-z][0-9A-Za-z._\-]{0,31}$")
]
Description = Annotated[str, StringConstraints(max_length=2000)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ----------------------------- registry ----------------------------------- #
class FeatureSetCreate(BaseModel):
    name: Identifier
    entity_type: Identifier
    description: Description = ""


class FeatureBase(BaseModel):
    description: Description = ""
    sql_template: Annotated[str, StringConstraints(min_length=1, max_length=4000)]
    window_days: int = Field(default=30, ge=1, le=3650)
    default_value: float = 0.0


class FeatureCreate(FeatureBase):
    name: Identifier


class FeatureUpdate(FeatureBase):
    pass


class FeatureOut(ORM):
    id: int
    feature_set_id: int
    name: str
    description: str
    sql_template: str
    window_days: int
    default_value: float
    created_at: datetime


class VersionCreate(BaseModel):
    version: VersionTag


class VersionOut(ORM):
    id: int
    feature_set_id: int
    version: str
    spec: list[dict[str, Any]]
    spec_hash: str
    created_by: str | None
    created_at: datetime


class VersionSummary(BaseModel):
    id: int
    version: str
    feature_set_id: int
    feature_set_name: str
    feature_names: list[str]
    created_at: datetime


class FeatureSetOut(ORM):
    id: int
    name: str
    entity_type: str
    description: str
    created_by: str | None
    created_at: datetime


class FeatureSetDetail(FeatureSetOut):
    features: list[FeatureOut]
    versions: list[VersionOut]


class FeaturePreviewRequest(BaseModel):
    sql_template: Annotated[str, StringConstraints(min_length=1, max_length=4000)]
    window_days: int = Field(default=30, ge=1, le=3650)
    as_of: datetime | None = None


class FeaturePreviewOut(BaseModel):
    as_of: datetime
    row_count: int
    sample: list[dict[str, Any]]


# ----------------------------- jobs --------------------------------------- #
class OfflineMaterializeRequest(BaseModel):
    as_of: list[datetime] | None = Field(default=None, max_length=200)


class OnlineMaterializeRequest(BaseModel):
    as_of: datetime | None = None


class JobOut(ORM):
    id: int
    kind: str
    status: str
    params: dict[str, Any]
    result: dict[str, Any] | None
    error: str | None
    created_by: str | None
    created_at: datetime
    finished_at: datetime | None


# ----------------------------- models / serving --------------------------- #
class TrainRequest(BaseModel):
    name: Identifier
    version_id: int


class ModelOut(ORM):
    id: int
    name: str
    version_id: int
    feature_names: list[str]
    sha256: str
    metrics: dict[str, Any]
    is_active: bool
    created_by: str | None
    created_at: datetime


class PredictRequest(BaseModel):
    entity_id: EntityId
    model_id: int | None = None


class PredictOut(BaseModel):
    model_id: int
    entity_id: str
    score: float
    features: dict[str, float]
    missing_features: list[str]
    latency_ms: float


class OnlineVectorOut(BaseModel):
    version_id: int
    entity_id: str
    as_of: datetime | None
    features: dict[str, float]
    missing_features: list[str]


class ConsistencyReportOut(ORM):
    id: int
    version_id: int
    as_of: datetime
    entities_checked: int
    results: list[dict[str, Any]]
    overall_mismatch_rate: float
    created_at: datetime
