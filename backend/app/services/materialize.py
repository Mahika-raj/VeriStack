"""Compute features from source data and write them to the offline/online stores."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import delete, distinct, insert, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_feature_engine
from app.models import FeatureSetVersion, Label, OfflineFeatureValue, OnlineFeatureValue
from app.sql_safety import run_feature_query
from app.timeutil import now_utc, utc

MAX_DEFAULT_SNAPSHOTS = 100


def compute_features(
    spec: list[dict[str, Any]], as_of: datetime
) -> dict[str, dict[str, float]]:
    """Run every feature template at ``as_of``. Returns {feature: {entity: value}}."""
    settings = get_settings()
    engine = get_feature_engine()
    as_of = utc(as_of)
    out: dict[str, dict[str, float]] = {}
    for feat in spec:
        out[feat["name"]] = run_feature_query(
            engine,
            feat["sql_template"],
            as_of=as_of,
            window_start=as_of - timedelta(days=int(feat["window_days"])),
            timeout_ms=settings.feature_query_timeout_ms,
            max_rows=settings.feature_query_max_rows,
            max_length=settings.feature_sql_max_length,
        )
    return out


def default_snapshot_times(db: Session) -> list[datetime]:
    """Default offline snapshots: the distinct label timestamps (point-in-time)."""
    rows = db.scalars(
        select(distinct(Label.ts)).order_by(Label.ts.desc()).limit(MAX_DEFAULT_SNAPSHOTS)
    ).all()
    return sorted(utc(r) for r in rows)


def materialize_offline(
    db: Session, version: FeatureSetVersion, as_of_list: list[datetime] | None
) -> dict[str, Any]:
    snapshots = [utc(t) for t in as_of_list] if as_of_list else default_snapshot_times(db)
    if not snapshots:
        raise ValueError("No snapshot times given and no labels exist to derive them from")
    total = 0
    for as_of in snapshots:
        computed = compute_features(version.spec, as_of)
        db.execute(
            delete(OfflineFeatureValue).where(
                OfflineFeatureValue.version_id == version.id,
                OfflineFeatureValue.as_of == as_of,
            )
        )
        rows = [
            {
                "version_id": version.id,
                "entity_id": entity,
                "feature_name": fname,
                "as_of": as_of,
                "value": value,
            }
            for fname, values in computed.items()
            for entity, value in values.items()
        ]
        if rows:
            db.execute(insert(OfflineFeatureValue), rows)
        total += len(rows)
    db.commit()
    return {
        "snapshots": len(snapshots),
        "rows_written": total,
        "first_as_of": snapshots[0].isoformat(),
        "last_as_of": snapshots[-1].isoformat(),
    }


def materialize_online(
    db: Session, version: FeatureSetVersion, as_of: datetime | None
) -> dict[str, Any]:
    as_of = utc(as_of) if as_of else now_utc()
    computed = compute_features(version.spec, as_of)
    now = now_utc()
    rows = [
        {
            "version_id": version.id,
            "entity_id": entity,
            "feature_name": fname,
            "as_of": as_of,
            "value": value,
            "updated_at": now,
        }
        for fname, values in computed.items()
        for entity, value in values.items()
    ]
    # Replace the snapshot atomically (single transaction).
    db.execute(delete(OnlineFeatureValue).where(OnlineFeatureValue.version_id == version.id))
    if rows:
        db.execute(insert(OnlineFeatureValue), rows)
    db.commit()
    entities = {r["entity_id"] for r in rows}
    return {"as_of": as_of.isoformat(), "rows_written": len(rows), "entities": len(entities)}
