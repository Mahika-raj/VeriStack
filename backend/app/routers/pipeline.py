"""Materialization jobs, training, serving, verification and monitoring."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import CurrentUser
from app.config import Settings, get_settings
from app.db import get_db
from app.models import ConsistencyReport, Job, ModelArtifact
from app.schemas import (
    ConsistencyReportOut,
    EntityId,
    JobOut,
    ModelOut,
    OfflineMaterializeRequest,
    OnlineMaterializeRequest,
    OnlineVectorOut,
    PredictOut,
    PredictRequest,
    TrainRequest,
)
from app.services import jobs, registry, serving, training, verification
from app.services.registry import NotFound
from app.services.training import build_training_frame

router = APIRouter(prefix="/api", tags=["pipeline"])
DB = Annotated[Session, Depends(get_db)]


def _start(db: Session, kind: str, params: dict[str, Any], user_id: str) -> Job:
    job = jobs.create_job(db, kind, params, user_id)
    jobs.dispatch(job)
    db.refresh(job)
    return job


# ------------------------------- jobs ------------------------------------- #
@router.post("/versions/{version_id}/materialize/offline", response_model=JobOut,
             status_code=status.HTTP_202_ACCEPTED)
def materialize_offline(
    version_id: int, body: OfflineMaterializeRequest, db: DB, user: CurrentUser
) -> Job:
    registry.get_version(db, version_id)
    params = {
        "version_id": version_id,
        "as_of": [t.isoformat() for t in body.as_of] if body.as_of else None,
    }
    return _start(db, "offline", params, user.id)


@router.post("/versions/{version_id}/materialize/online", response_model=JobOut,
             status_code=status.HTTP_202_ACCEPTED)
def materialize_online(
    version_id: int, body: OnlineMaterializeRequest, db: DB, user: CurrentUser
) -> Job:
    registry.get_version(db, version_id)
    params = {"version_id": version_id, "as_of": body.as_of.isoformat() if body.as_of else None}
    return _start(db, "online", params, user.id)


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(db: DB, _: CurrentUser, limit: int = Query(50, ge=1, le=200)) -> list[Job]:
    return list(db.scalars(select(Job).order_by(Job.id.desc()).limit(limit)).all())


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: DB, _: CurrentUser) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise NotFound("Job not found")
    return job


# ------------------------------- training --------------------------------- #
@router.get("/versions/{version_id}/training-data")
def training_data_preview(
    version_id: int, db: DB, _: CurrentUser, limit: int = Query(50, ge=1, le=500)
) -> dict[str, Any]:
    version = registry.get_version(db, version_id)
    df = build_training_frame(db, version)
    head = df.head(limit).copy()
    for col in ("ts", "as_of"):
        if col in head:
            head[col] = head[col].astype(str)
    return {
        "rows": int(len(df)),
        "positive_rate": float(df["label"].mean()) if len(df) else None,
        "columns": list(df.columns),
        "sample": head.to_dict(orient="records"),
    }


@router.post("/models/train", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED)
def train(body: TrainRequest, db: DB, user: CurrentUser) -> Job:
    registry.get_version(db, body.version_id)
    return _start(db, "train", {"version_id": body.version_id, "name": body.name}, user.id)


@router.get("/models", response_model=list[ModelOut])
def list_models(db: DB, _: CurrentUser) -> list[ModelArtifact]:
    return list(db.scalars(select(ModelArtifact).order_by(ModelArtifact.id.desc())).all())


@router.get("/models/{model_id}", response_model=ModelOut)
def get_model(model_id: int, db: DB, _: CurrentUser) -> ModelArtifact:
    return serving.resolve_model(db, model_id)


@router.post("/models/{model_id}/activate", response_model=ModelOut)
def activate_model(model_id: int, db: DB, _: CurrentUser) -> ModelArtifact:
    return training.activate_model(db, serving.resolve_model(db, model_id))


# ------------------------------- serving ---------------------------------- #
@router.get("/versions/{version_id}/online/{entity_id}", response_model=OnlineVectorOut)
def online_vector(version_id: int, entity_id: EntityId, db: DB, _: CurrentUser) -> OnlineVectorOut:
    version = registry.get_version(db, version_id)
    features, missing, as_of = serving.get_online_vector(db, version, entity_id)
    return OnlineVectorOut(
        version_id=version_id,
        entity_id=entity_id,
        as_of=as_of,
        features=features,
        missing_features=missing,
    )


@router.post("/predict", response_model=PredictOut)
def predict(body: PredictRequest, db: DB, _: CurrentUser) -> dict[str, Any]:
    try:
        return serving.predict(db, body.entity_id, body.model_id)
    except training.ArtifactIntegrityError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Model artifact failed integrity check; retrain or contact an admin",
        ) from None


# ------------------------------- verification ----------------------------- #
@router.post("/versions/{version_id}/consistency", response_model=JobOut,
             status_code=status.HTTP_202_ACCEPTED)
def run_consistency(version_id: int, db: DB, user: CurrentUser) -> Job:
    registry.get_version(db, version_id)
    return _start(db, "consistency", {"version_id": version_id}, user.id)


@router.get("/versions/{version_id}/consistency", response_model=list[ConsistencyReportOut])
def list_consistency(
    version_id: int, db: DB, _: CurrentUser, limit: int = Query(20, ge=1, le=100)
) -> list[ConsistencyReport]:
    return list(
        db.scalars(
            select(ConsistencyReport)
            .where(ConsistencyReport.version_id == version_id)
            .order_by(ConsistencyReport.id.desc())
            .limit(limit)
        ).all()
    )


@router.get("/models/{model_id}/monitoring")
def monitoring(
    model_id: int, db: DB, _: CurrentUser, hours: int = Query(24, ge=1, le=24 * 30)
) -> dict[str, Any]:
    return verification.model_monitoring(db, serving.resolve_model(db, model_id), hours)


# ------------------------------- demo ------------------------------------- #
@router.post("/demo/seed")
def seed_demo(
    db: DB, _: CurrentUser, settings: Annotated[Settings, Depends(get_settings)]
) -> dict[str, int]:
    """Load synthetic demo data. Disabled in production (it replaces source tables)."""
    if settings.environment == "production":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Disabled in production")
    from app.seed import seed

    return seed(db)
