"""End-to-end: registry -> offline backfill -> train -> online -> predict -> verify."""

from datetime import timedelta

from sqlalchemy import func, insert, select

from app.models import Event, ModelArtifact, OnlineFeatureValue
from app.services.registry import get_version
from app.services.training import build_training_frame
from app.timeutil import utc


def _setup_version(client) -> tuple[int, int]:
    fs = client.get("/api/feature-sets").json()[0]
    assert fs["name"] == "customer"
    r = client.post(f"/api/feature-sets/{fs['id']}/versions", json={"version": "v0.1"})
    assert r.status_code == 201, r.text
    return fs["id"], r.json()["id"]


def _ok(r):
    assert r.status_code in (200, 201, 202), r.text
    body = r.json()
    if "status" in body and "kind" in body:
        assert body["status"] == "succeeded", body
    return body


def test_full_workflow(client, seeded, db):
    fs_id, vid = _setup_version(client)

    versions = _ok(client.get("/api/versions"))
    assert versions[0]["id"] == vid and versions[0]["feature_set_name"] == "customer"

    detail = _ok(client.get(f"/api/feature-sets/{fs_id}"))
    assert [f["name"] for f in detail["features"]] == [
        "logins_7d", "purchases_30d", "avg_session_time_14d"
    ]
    # Versions are immutable snapshots: duplicates are rejected.
    assert client.post(f"/api/feature-sets/{fs_id}/versions",
                       json={"version": "v0.1"}).status_code == 409

    offline = _ok(client.post(f"/api/versions/{vid}/materialize/offline", json={}))
    assert offline["result"]["snapshots"] >= 2
    assert offline["result"]["rows_written"] > 0

    preview = _ok(client.get(f"/api/versions/{vid}/training-data?limit=5"))
    assert preview["rows"] > 50
    assert 0 < preview["positive_rate"] < 1

    train = _ok(client.post("/api/models/train", json={"name": "churn_lr", "version_id": vid}))
    model_id = train["result"]["model_id"]
    model = _ok(client.get(f"/api/models/{model_id}"))
    assert model["is_active"]
    assert model["metrics"]["auc"] > 0.6, model["metrics"]

    online = _ok(client.post(f"/api/versions/{vid}/materialize/online", json={}))
    assert online["result"]["entities"] > 0

    # An entity that has every feature in the online store.
    entity = db.scalar(
        select(OnlineFeatureValue.entity_id)
        .group_by(OnlineFeatureValue.entity_id)
        .having(func.count() == 3)
        .limit(1)
    )
    assert entity
    vec = _ok(client.get(f"/api/versions/{vid}/online/{entity}"))
    assert set(vec["features"]) == set(model["feature_names"])

    pred = _ok(client.post("/api/predict", json={"entity_id": entity}))
    assert 0.0 <= pred["score"] <= 1.0
    assert pred["model_id"] == model_id

    unknown = _ok(client.post("/api/predict", json={"entity_id": "no_such_customer"}))
    assert sorted(unknown["missing_features"]) == sorted(model["feature_names"])

    report_job = _ok(client.post(f"/api/versions/{vid}/consistency"))
    assert report_job["result"]["overall_mismatch_rate"] == 0.0

    mon = _ok(client.get(f"/api/models/{model_id}/monitoring"))
    assert mon["predictions"] == 2
    assert mon["missing_feature_rate"] == 0.5
    assert mon["latency_ms"]["p50"] > 0
    assert sum(mon["score_histogram"]) == 2


def test_consistency_detects_late_arriving_data(client, seeded, db):
    _, vid = _setup_version(client)
    online = _ok(client.post(f"/api/versions/{vid}/materialize/online", json={}))
    as_of = online["result"]["as_of"]

    # Late events that happened before the online snapshot but arrived after it.
    from datetime import datetime

    ts = utc(datetime.fromisoformat(as_of)) - timedelta(hours=1)
    db.execute(insert(Event), [
        {"entity_id": f"cust_{i:04d}", "event_type": "login", "value": 1.0, "ts": ts}
        for i in range(10)
    ])
    db.commit()

    _ok(client.post(f"/api/versions/{vid}/consistency"))
    reports = _ok(client.get(f"/api/versions/{vid}/consistency"))
    latest = reports[0]
    by_feature = {r["feature"]: r for r in latest["results"]}
    assert by_feature["logins_7d"]["mismatches"] == 10
    assert by_feature["purchases_30d"]["mismatches"] == 0
    assert latest["overall_mismatch_rate"] > 0


def test_training_frame_is_point_in_time_correct(client, seeded, db):
    _, vid = _setup_version(client)
    _ok(client.post(f"/api/versions/{vid}/materialize/offline", json={}))
    df = build_training_frame(db, get_version(db, vid))
    assert len(df) > 0
    assert (df["as_of"] <= df["ts"]).all(), "features must never come from the future"


def test_failed_job_reports_error(client, seeded):
    _, vid = _setup_version(client)
    r = client.post("/api/models/train", json={"name": "m", "version_id": vid})
    assert r.status_code == 202
    job = r.json()
    assert job["status"] == "failed"
    assert "offline materialization" in job["error"]


def test_tampered_model_artifact_is_not_loaded(client, seeded, db):
    from app.config import get_settings
    from app.services import training

    _, vid = _setup_version(client)
    _ok(client.post(f"/api/versions/{vid}/materialize/offline", json={}))
    _ok(client.post(f"/api/versions/{vid}/materialize/online", json={}))
    model_id = _ok(client.post("/api/models/train",
                               json={"name": "m", "version_id": vid}))["result"]["model_id"]
    model = db.get(ModelArtifact, model_id)
    path = get_settings().artifact_dir / model.artifact_file
    path.write_bytes(path.read_bytes() + b"tampered")
    training._cache.clear()

    r = client.post("/api/predict", json={"entity_id": "cust_0001"})
    assert r.status_code == 503
    assert "integrity" in r.json()["detail"]


def test_preview_feature(client, seeded):
    r = client.post("/api/features/preview", json={
        "sql_template": "SELECT entity_id, COUNT(*) AS value FROM events "
                        "WHERE ts > :window_start AND ts <= :as_of GROUP BY entity_id",
        "window_days": 30,
    })
    body = _ok(r)
    assert body["row_count"] > 0
    assert len(body["sample"]) <= 20


def test_not_found(client):
    assert client.get("/api/feature-sets/999").status_code == 404
    assert client.post("/api/predict", json={"entity_id": "x"}).status_code == 404
