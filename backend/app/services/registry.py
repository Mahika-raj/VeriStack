import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Feature, FeatureSet, FeatureSetVersion
from app.sql_safety import validate_feature_sql


class NotFound(LookupError):
    pass


class Conflict(ValueError):
    pass


def get_feature_set(db: Session, feature_set_id: int) -> FeatureSet:
    fs = db.get(FeatureSet, feature_set_id)
    if fs is None:
        raise NotFound("Feature set not found")
    return fs


def get_version(db: Session, version_id: int) -> FeatureSetVersion:
    v = db.get(FeatureSetVersion, version_id)
    if v is None:
        raise NotFound("Feature set version not found")
    return v


def create_feature_set(
    db: Session, *, name: str, entity_type: str, description: str, user_id: str | None
) -> FeatureSet:
    if db.scalar(select(FeatureSet).where(FeatureSet.name == name)):
        raise Conflict(f"Feature set '{name}' already exists")
    fs = FeatureSet(
        name=name, entity_type=entity_type, description=description, created_by=user_id
    )
    db.add(fs)
    db.commit()
    db.refresh(fs)
    return fs


def add_feature(
    db: Session,
    fs: FeatureSet,
    *,
    name: str,
    sql_template: str,
    window_days: int,
    default_value: float,
    description: str,
) -> Feature:
    validate_feature_sql(sql_template, get_settings().feature_sql_max_length)
    if any(f.name == name for f in fs.features):
        raise Conflict(f"Feature '{name}' already exists in this feature set")
    feat = Feature(
        feature_set_id=fs.id,
        name=name,
        sql_template=sql_template,
        window_days=window_days,
        default_value=default_value,
        description=description,
    )
    db.add(feat)
    db.commit()
    db.refresh(feat)
    return feat


def update_feature(
    db: Session,
    feat: Feature,
    *,
    sql_template: str,
    window_days: int,
    default_value: float,
    description: str,
) -> Feature:
    validate_feature_sql(sql_template, get_settings().feature_sql_max_length)
    feat.sql_template = sql_template
    feat.window_days = window_days
    feat.default_value = default_value
    feat.description = description
    db.commit()
    db.refresh(feat)
    return feat


def _spec_hash(spec: list[dict]) -> str:
    return hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()


def publish_version(
    db: Session, fs: FeatureSet, *, version: str, user_id: str | None
) -> FeatureSetVersion:
    if not fs.features:
        raise Conflict("Add at least one feature before publishing a version")
    if any(v.version == version for v in fs.versions):
        raise Conflict(f"Version '{version}' already exists")
    spec: list[dict[str, Any]] = [
        {
            "name": f.name,
            "sql_template": f.sql_template,
            "window_days": f.window_days,
            "default_value": f.default_value,
            "description": f.description,
        }
        for f in fs.features
    ]
    for f in spec:  # re-validate in case rules tightened since the feature was saved
        validate_feature_sql(f["sql_template"], get_settings().feature_sql_max_length)
    v = FeatureSetVersion(
        feature_set_id=fs.id,
        version=version,
        spec=spec,
        spec_hash=_spec_hash(spec),
        created_by=user_id,
    )
    db.add(v)
    db.commit()
    db.refresh(v)
    return v
