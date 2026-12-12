from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.db import get_db
from app.models import Feature, FeatureSet, FeatureSetVersion
from app.schemas import (
    FeatureCreate,
    FeatureOut,
    FeaturePreviewOut,
    FeaturePreviewRequest,
    FeatureSetCreate,
    FeatureSetDetail,
    FeatureSetOut,
    FeatureUpdate,
    VersionCreate,
    VersionOut,
    VersionSummary,
)
from app.services import registry
from app.services.materialize import compute_features
from app.services.registry import NotFound
from app.timeutil import now_utc

router = APIRouter(prefix="/api", tags=["registry"])
DB = Annotated[Session, Depends(get_db)]


@router.get("/feature-sets", response_model=list[FeatureSetOut])
def list_feature_sets(db: DB, _: CurrentUser) -> list[FeatureSet]:
    return list(db.scalars(select(FeatureSet).order_by(FeatureSet.id)).all())


@router.post("/feature-sets", response_model=FeatureSetOut, status_code=status.HTTP_201_CREATED)
def create_feature_set(body: FeatureSetCreate, db: DB, user: CurrentUser) -> FeatureSet:
    return registry.create_feature_set(
        db,
        name=body.name,
        entity_type=body.entity_type,
        description=body.description,
        user_id=user.id,
    )


@router.get("/feature-sets/{feature_set_id}", response_model=FeatureSetDetail)
def get_feature_set(feature_set_id: int, db: DB, _: CurrentUser) -> FeatureSet:
    return registry.get_feature_set(db, feature_set_id)


@router.delete("/feature-sets/{feature_set_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_feature_set(feature_set_id: int, db: DB, _: CurrentUser) -> None:
    fs = registry.get_feature_set(db, feature_set_id)
    db.delete(fs)
    db.commit()


@router.post(
    "/feature-sets/{feature_set_id}/features",
    response_model=FeatureOut,
    status_code=status.HTTP_201_CREATED,
)
def add_feature(feature_set_id: int, body: FeatureCreate, db: DB, _: CurrentUser) -> Feature:
    fs = registry.get_feature_set(db, feature_set_id)
    return registry.add_feature(db, fs, **body.model_dump())


@router.put("/features/{feature_id}", response_model=FeatureOut)
def update_feature(feature_id: int, body: FeatureUpdate, db: DB, _: CurrentUser) -> Feature:
    feat = db.get(Feature, feature_id)
    if feat is None:
        raise NotFound("Feature not found")
    return registry.update_feature(db, feat, **body.model_dump())


@router.delete("/features/{feature_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_feature(feature_id: int, db: DB, _: CurrentUser) -> None:
    feat = db.get(Feature, feature_id)
    if feat is None:
        raise NotFound("Feature not found")
    db.delete(feat)
    db.commit()


@router.post("/features/preview", response_model=FeaturePreviewOut)
def preview_feature(body: FeaturePreviewRequest, _: CurrentUser) -> FeaturePreviewOut:
    """Validate a SQL template and run it once (read-only) to show sample output."""
    as_of = body.as_of or now_utc()
    spec = [{"name": "preview", "sql_template": body.sql_template, "window_days": body.window_days}]
    values = compute_features(spec, as_of)["preview"]
    sample = [{"entity_id": k, "value": v} for k, v in list(sorted(values.items()))[:20]]
    return FeaturePreviewOut(as_of=as_of, row_count=len(values), sample=sample)


@router.post(
    "/feature-sets/{feature_set_id}/versions",
    response_model=VersionOut,
    status_code=status.HTTP_201_CREATED,
)
def publish_version(feature_set_id: int, body: VersionCreate, db: DB, user: CurrentUser):
    fs = registry.get_feature_set(db, feature_set_id)
    return registry.publish_version(db, fs, version=body.version, user_id=user.id)


@router.get("/versions", response_model=list[VersionSummary])
def list_versions(db: DB, _: CurrentUser) -> list[VersionSummary]:
    rows = db.execute(
        select(FeatureSetVersion, FeatureSet.name)
        .join(FeatureSet, FeatureSet.id == FeatureSetVersion.feature_set_id)
        .order_by(FeatureSetVersion.id.desc())
    ).all()
    return [
        VersionSummary(
            id=v.id,
            version=v.version,
            feature_set_id=v.feature_set_id,
            feature_set_name=name,
            feature_names=v.feature_names,
            created_at=v.created_at,
        )
        for v, name in rows
    ]


@router.get("/versions/{version_id}", response_model=VersionOut)
def get_version(version_id: int, db: DB, _: CurrentUser):
    return registry.get_version(db, version_id)
