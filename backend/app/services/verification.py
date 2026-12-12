"""Offline/online consistency checks and serving monitoring."""

import math
from datetime import timedelta
from typing import Any

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    ConsistencyReport,
    FeatureSetVersion,
    ModelArtifact,
    OfflineFeatureValue,
    OnlineFeatureValue,
    PredictionLog,
)
from app.services.materialize import materialize_offline
from app.services.training import SCORE_BINS
from app.timeutil import now_utc, utc

REL_TOL = 1e-6
MIN_PREDICTIONS_FOR_DRIFT = 30
ABS_TOL = 1e-9


def run_consistency_check(db: Session, version: FeatureSetVersion) -> ConsistencyReport:
    """Compare the online store with an offline backfill at the same as_of.

    Mismatches reveal training/serving skew, e.g. late-arriving or corrected
    source data that the online snapshot never saw.
    """
    as_of_raw = db.scalar(
        select(func.max(OnlineFeatureValue.as_of)).where(
            OnlineFeatureValue.version_id == version.id
        )
    )
    if as_of_raw is None:
        raise ValueError("Online store is empty for this version; run online materialization first")
    as_of = utc(as_of_raw)

    materialize_offline(db, version, [as_of])

    def load(model: type[OnlineFeatureValue] | type[OfflineFeatureValue]) -> dict:
        rows = db.execute(
            select(model.entity_id, model.feature_name, model.value).where(
                model.version_id == version.id, model.as_of == as_of
            )
        ).all()
        return {(r.entity_id, r.feature_name): float(r.value) for r in rows}

    online = load(OnlineFeatureValue)
    offline = load(OfflineFeatureValue)
    entities = {e for e, _ in online} | {e for e, _ in offline}

    results: list[dict[str, Any]] = []
    total_cmp = total_mis = 0
    for f in version.spec:
        name, default = f["name"], float(f["default_value"])
        mismatches = missing_on = missing_off = 0
        for e in entities:
            on = online.get((e, name))
            off = offline.get((e, name))
            missing_on += on is None
            missing_off += off is None
            a = default if on is None else on
            b = default if off is None else off
            if not math.isclose(a, b, rel_tol=REL_TOL, abs_tol=ABS_TOL):
                mismatches += 1
        compared = len(entities)
        total_cmp += compared
        total_mis += mismatches
        results.append(
            {
                "feature": name,
                "compared": compared,
                "mismatches": mismatches,
                "mismatch_rate": (mismatches / compared) if compared else 0.0,
                "missing_online": missing_on,
                "missing_offline": missing_off,
            }
        )

    report = ConsistencyReport(
        version_id=version.id,
        as_of=as_of,
        entities_checked=len(entities),
        results=results,
        overall_mismatch_rate=(total_mis / total_cmp) if total_cmp else 0.0,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def _psi(expected: list[int], actual: list[int]) -> float | None:
    e = np.asarray(expected, dtype=float)
    a = np.asarray(actual, dtype=float)
    if e.sum() == 0 or a.sum() == 0:
        return None
    e = np.clip(e / e.sum(), 1e-4, None)
    a = np.clip(a / a.sum(), 1e-4, None)
    return float(np.sum((a - e) * np.log(a / e)))


def model_monitoring(db: Session, model: ModelArtifact, hours: int) -> dict[str, Any]:
    since = now_utc() - timedelta(hours=hours)
    rows = db.execute(
        select(
            PredictionLog.score,
            PredictionLog.latency_ms,
            PredictionLog.missing_features,
            PredictionLog.total_features,
            PredictionLog.created_at,
        )
        .where(PredictionLog.model_id == model.id, PredictionLog.created_at >= since)
        .order_by(PredictionLog.created_at)
        .limit(50_000)
    ).all()

    n = len(rows)
    out: dict[str, Any] = {"model_id": model.id, "window_hours": hours, "predictions": n}
    if n == 0:
        out.update(
            latency_ms={"p50": None, "p95": None, "p99": None},
            missing_feature_rate=None,
            score_histogram=[0] * (len(SCORE_BINS) - 1),
            training_score_histogram=model.metrics.get("score_histogram"),
            psi=None,
            drift="no data",
            timeseries=[],
        )
        return out

    scores = np.array([r.score for r in rows])
    lat = np.array([r.latency_ms for r in rows])
    missing = sum(r.missing_features for r in rows)
    total = sum(r.total_features for r in rows) or 1
    hist, _ = np.histogram(scores, bins=SCORE_BINS)
    train_hist = model.metrics.get("score_histogram")
    psi = _psi(train_hist, hist.tolist()) if train_hist else None

    buckets: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = utc(r.created_at).strftime("%Y-%m-%dT%H:00Z")
        b = buckets.setdefault(key, {"hour": key, "count": 0, "lat_sum": 0.0, "score_sum": 0.0})
        b["count"] += 1
        b["lat_sum"] += r.latency_ms
        b["score_sum"] += r.score

    out.update(
        latency_ms={
            "p50": float(np.percentile(lat, 50)),
            "p95": float(np.percentile(lat, 95)),
            "p99": float(np.percentile(lat, 99)),
        },
        missing_feature_rate=missing / total,
        score_histogram=hist.tolist(),
        training_score_histogram=train_hist,
        mean_score=float(scores.mean()),
        psi=psi,
        drift=(
            "insufficient data" if n < MIN_PREDICTIONS_FOR_DRIFT
            else "unknown" if psi is None
            else "significant" if psi > 0.25
            else "moderate" if psi > 0.1
            else "stable"
        ),
        timeseries=[
            {
                "hour": b["hour"],
                "count": b["count"],
                "avg_latency_ms": b["lat_sum"] / b["count"],
                "avg_score": b["score_sum"] / b["count"],
            }
            for b in buckets.values()
        ],
    )
    return out
