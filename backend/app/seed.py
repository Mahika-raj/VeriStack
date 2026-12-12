"""Synthetic demo data: customer activity events, churn labels and a demo feature set.

Run with:  python -m app.seed
"""

import random
from datetime import timedelta

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.models import Event, Feature, FeatureSet, Label
from app.timeutil import now_utc

DEMO_FEATURES = [
    {
        "name": "logins_7d",
        "description": "Number of logins in the last 7 days",
        "window_days": 7,
        "default_value": 0.0,
        "sql_template": (
            "SELECT entity_id, COUNT(*) AS value\n"
            "FROM events\n"
            "WHERE event_type = 'login' AND ts > :window_start AND ts <= :as_of\n"
            "GROUP BY entity_id"
        ),
    },
    {
        "name": "purchases_30d",
        "description": "Total purchase amount in the last 30 days",
        "window_days": 30,
        "default_value": 0.0,
        "sql_template": (
            "SELECT entity_id, SUM(value) AS value\n"
            "FROM events\n"
            "WHERE event_type = 'purchase' AND ts > :window_start AND ts <= :as_of\n"
            "GROUP BY entity_id"
        ),
    },
    {
        "name": "avg_session_time_14d",
        "description": "Average session length (minutes) in the last 14 days",
        "window_days": 14,
        "default_value": 0.0,
        "sql_template": (
            "SELECT entity_id, AVG(value) AS value\n"
            "FROM events\n"
            "WHERE event_type = 'session' AND ts > :window_start AND ts <= :as_of\n"
            "GROUP BY entity_id"
        ),
    },
]

CHURN_HORIZON_DAYS = 14


def seed(
    db: Session, *, customers: int = 200, days: int = 120, seed_value: int = 42
) -> dict[str, int]:
    rng = random.Random(seed_value)
    end = now_utc().replace(minute=0, second=0, microsecond=0)
    start = end - timedelta(days=days)

    db.execute(delete(Event))
    db.execute(delete(Label))

    events: list[dict] = []
    activity: dict[str, list] = {}
    for i in range(customers):
        cid = f"cust_{i:04d}"
        engagement = rng.betavariate(2, 2)  # latent propensity to stay active
        # Some customers drift away halfway through the period.
        decay_day = rng.randint(days // 3, days) if rng.random() < 0.35 else days + 1
        logins = []
        for d in range(days):
            day = start + timedelta(days=d)
            level = engagement * (0.15 if d >= decay_day else 1.0)
            if rng.random() < level:
                ts = day + timedelta(hours=rng.uniform(0, 23.9))
                logins.append(ts)
                events.append({"entity_id": cid, "event_type": "login", "value": 1.0, "ts": ts})
                if rng.random() < 0.8:
                    events.append(
                        {
                            "entity_id": cid,
                            "event_type": "session",
                            "value": round(rng.gammavariate(2, 5 + 20 * engagement), 2),
                            "ts": ts + timedelta(minutes=1),
                        }
                    )
                if rng.random() < 0.15 * level:
                    events.append(
                        {
                            "entity_id": cid,
                            "event_type": "purchase",
                            "value": round(rng.uniform(5, 200), 2),
                            "ts": ts + timedelta(minutes=5),
                        }
                    )
        activity[cid] = logins

    # Churn label at each snapshot: no login during the following 14 days.
    labels: list[dict] = []
    snapshot = start + timedelta(days=30)
    while snapshot + timedelta(days=CHURN_HORIZON_DAYS) <= end:
        horizon = snapshot + timedelta(days=CHURN_HORIZON_DAYS)
        for cid, logins in activity.items():
            churned = not any(snapshot < t <= horizon for t in logins)
            labels.append({"entity_id": cid, "label": int(churned), "ts": snapshot})
        snapshot += timedelta(days=14)

    if events:
        db.execute(insert(Event), events)
    if labels:
        db.execute(insert(Label), labels)

    if not db.scalar(select(FeatureSet).where(FeatureSet.name == "customer")):
        fs = FeatureSet(
            name="customer",
            entity_type="customer",
            description="Customer engagement features for churn prediction (demo)",
            created_by="seed",
        )
        db.add(fs)
        db.flush()
        for f in DEMO_FEATURES:
            db.add(Feature(feature_set_id=fs.id, **f))
    db.commit()
    return {"customers": customers, "events": len(events), "labels": len(labels)}


if __name__ == "__main__":
    from app.db import get_sessionmaker

    with get_sessionmaker()() as session:
        print(seed(session))
