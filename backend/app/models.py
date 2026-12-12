from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Source data (demo). Feature SQL templates read from these tables.
# --------------------------------------------------------------------------- #
class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    event_type: Mapped[str] = mapped_column(String(32))
    value: Mapped[float] = mapped_column(Float, default=0.0)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_events_type_ts", "event_type", "ts"),)


class Label(Base):
    __tablename__ = "labels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    label: Mapped[int] = mapped_column(Integer)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# --------------------------------------------------------------------------- #
# Feature registry
# --------------------------------------------------------------------------- #
class FeatureSet(Base):
    __tablename__ = "feature_sets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(63), unique=True)
    entity_type: Mapped[str] = mapped_column(String(63))
    description: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    features: Mapped[list["Feature"]] = relationship(
        back_populates="feature_set", cascade="all, delete-orphan", order_by="Feature.id"
    )
    versions: Mapped[list["FeatureSetVersion"]] = relationship(
        back_populates="feature_set",
        cascade="all, delete-orphan",
        order_by="FeatureSetVersion.id",
    )


class Feature(Base):
    __tablename__ = "features"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    feature_set_id: Mapped[int] = mapped_column(
        ForeignKey("feature_sets.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(63))
    description: Mapped[str] = mapped_column(Text, default="")
    sql_template: Mapped[str] = mapped_column(Text)
    window_days: Mapped[int] = mapped_column(Integer, default=30)
    default_value: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    feature_set: Mapped[FeatureSet] = relationship(back_populates="features")

    __table_args__ = (UniqueConstraint("feature_set_id", "name"),)


class FeatureSetVersion(Base):
    """A frozen snapshot of a feature set's feature definitions."""

    __tablename__ = "feature_set_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    feature_set_id: Mapped[int] = mapped_column(
        ForeignKey("feature_sets.id", ondelete="CASCADE")
    )
    version: Mapped[str] = mapped_column(String(32))
    # list of {name, sql_template, window_days, default_value, description}
    spec: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    spec_hash: Mapped[str] = mapped_column(String(64))
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    feature_set: Mapped[FeatureSet] = relationship(back_populates="versions")

    __table_args__ = (UniqueConstraint("feature_set_id", "version"),)

    @property
    def feature_names(self) -> list[str]:
        return [f["name"] for f in self.spec]


# --------------------------------------------------------------------------- #
# Offline / online stores
# --------------------------------------------------------------------------- #
class OfflineFeatureValue(Base):
    __tablename__ = "offline_feature_values"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("feature_set_versions.id", ondelete="CASCADE")
    )
    entity_id: Mapped[str] = mapped_column(String(64))
    feature_name: Mapped[str] = mapped_column(String(63))
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    value: Mapped[float] = mapped_column(Float)

    __table_args__ = (
        UniqueConstraint("version_id", "entity_id", "feature_name", "as_of"),
        Index("ix_offline_version_asof", "version_id", "as_of"),
    )


class OnlineFeatureValue(Base):
    __tablename__ = "online_feature_values"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("feature_set_versions.id", ondelete="CASCADE")
    )
    entity_id: Mapped[str] = mapped_column(String(64))
    feature_name: Mapped[str] = mapped_column(String(63))
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    value: Mapped[float] = mapped_column(Float)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        UniqueConstraint("version_id", "entity_id", "feature_name"),
        Index("ix_online_version_entity", "version_id", "entity_id"),
    )


# --------------------------------------------------------------------------- #
# Jobs, models, predictions, verification
# --------------------------------------------------------------------------- #
class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(32))  # offline | online | train | consistency
    status: Mapped[str] = mapped_column(String(16), default="queued")
    params: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ModelArtifact(Base):
    __tablename__ = "models"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(63))
    version_id: Mapped[int] = mapped_column(
        ForeignKey("feature_set_versions.id", ondelete="CASCADE")
    )
    feature_names: Mapped[list[str]] = mapped_column(JSON)
    artifact_file: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(String(64))
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PredictionLog(Base):
    __tablename__ = "prediction_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id", ondelete="CASCADE"))
    entity_id: Mapped[str] = mapped_column(String(64))
    score: Mapped[float] = mapped_column(Float)
    latency_ms: Mapped[float] = mapped_column(Float)
    missing_features: Mapped[int] = mapped_column(Integer, default=0)
    total_features: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (Index("ix_predlog_model_created", "model_id", "created_at"),)


class ConsistencyReport(Base):
    __tablename__ = "consistency_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("feature_set_versions.id", ondelete="CASCADE")
    )
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    entities_checked: Mapped[int] = mapped_column(Integer)
    # list of {feature, compared, mismatches, mismatch_rate, missing_offline, missing_online}
    results: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    overall_mismatch_rate: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
