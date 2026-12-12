"""Online feature retrieval and predictions."""

import time
from datetime import datetime

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FeatureSetVersion, ModelArtifact, OnlineFeatureValue, PredictionLog
from app.services.registry import NotFound
from app.services.training import load_model
from app.timeutil import utc


def get_online_vector(
    db: Session, version: FeatureSetVersion, entity_id: str
) -> tuple[dict[str, float], list[str], datetime | None]:
    rows = db.execute(
        select(
            OnlineFeatureValue.feature_name, OnlineFeatureValue.value, OnlineFeatureValue.as_of
        ).where(
            OnlineFeatureValue.version_id == version.id,
            OnlineFeatureValue.entity_id == entity_id,
        )
    ).all()
    stored = {r.feature_name: float(r.value) for r in rows}
    as_of = utc(rows[0].as_of) if rows else None
    features: dict[str, float] = {}
    missing: list[str] = []
    for f in version.spec:
        if f["name"] in stored:
            features[f["name"]] = stored[f["name"]]
        else:
            features[f["name"]] = float(f["default_value"])
            missing.append(f["name"])
    return features, missing, as_of


def resolve_model(db: Session, model_id: int | None) -> ModelArtifact:
    if model_id is not None:
        model = db.get(ModelArtifact, model_id)
    else:
        model = db.scalar(select(ModelArtifact).where(ModelArtifact.is_active.is_(True)))
    if model is None:
        raise NotFound("Model not found" if model_id else "No active model; train one first")
    return model


def predict(db: Session, entity_id: str, model_id: int | None) -> dict:
    start = time.perf_counter()
    model = resolve_model(db, model_id)
    version = db.get(FeatureSetVersion, model.version_id)
    if version is None:
        raise NotFound("Model's feature set version no longer exists")
    features, missing, _ = get_online_vector(db, version, entity_id)
    estimator = load_model(model)
    x = np.array([[features[name] for name in model.feature_names]], dtype=float)
    score = float(estimator.predict_proba(x)[0, 1])
    latency_ms = (time.perf_counter() - start) * 1000.0

    db.add(
        PredictionLog(
            model_id=model.id,
            entity_id=entity_id,
            score=score,
            latency_ms=latency_ms,
            missing_features=len(missing),
            total_features=len(model.feature_names),
        )
    )
    db.commit()
    return {
        "model_id": model.id,
        "entity_id": entity_id,
        "score": score,
        "features": features,
        "missing_features": missing,
        "latency_ms": latency_ms,
    }
