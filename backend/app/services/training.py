"""Build point-in-time-correct training data and train a baseline model.

Model artifacts are joblib (pickle) files, and unpickling runs code. We only load
files that (a) we wrote ourselves into ARTIFACT_DIR under a random name and
(b) still match the SHA-256 recorded in the database when they were written.
"""

import hashlib
import io
import re
import secrets
import threading
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import FeatureSetVersion, Label, ModelArtifact, OfflineFeatureValue

SCORE_BINS = np.linspace(0.0, 1.0, 11)
_ARTIFACT_NAME = re.compile(r"^[a-f0-9]{32}\.joblib$")
MIN_TRAINING_ROWS = 20


def build_training_frame(db: Session, version: FeatureSetVersion) -> pd.DataFrame:
    """Join each label with the latest offline snapshot taken at or before it."""
    feature_names = version.feature_names
    defaults = {f["name"]: float(f["default_value"]) for f in version.spec}

    labels = pd.DataFrame(
        db.execute(select(Label.entity_id, Label.ts, Label.label)).all(),
        columns=["entity_id", "ts", "label"],
    )
    offline = pd.DataFrame(
        db.execute(
            select(
                OfflineFeatureValue.entity_id,
                OfflineFeatureValue.as_of,
                OfflineFeatureValue.feature_name,
                OfflineFeatureValue.value,
            ).where(OfflineFeatureValue.version_id == version.id)
        ).all(),
        columns=["entity_id", "as_of", "feature_name", "value"],
    )
    if labels.empty or offline.empty:
        return pd.DataFrame(columns=["entity_id", "ts", "as_of", *feature_names, "label"])

    labels["ts"] = pd.to_datetime(labels["ts"], utc=True)
    offline["as_of"] = pd.to_datetime(offline["as_of"], utc=True)

    # Snapshots exist for every entity at every as_of (missing -> default).
    snapshot_times = offline["as_of"].drop_duplicates()
    wide = offline.pivot_table(
        index=["entity_id", "as_of"], columns="feature_name", values="value", aggfunc="first"
    )
    entities = pd.Index(labels["entity_id"].unique(), name="entity_id")
    full_index = pd.MultiIndex.from_product(
        [entities, snapshot_times], names=["entity_id", "as_of"]
    )
    wide = wide.reindex(full_index).reindex(columns=feature_names)
    wide = wide.fillna(defaults).reset_index()

    # Point-in-time join: as_of <= label ts, never the future.
    labels = labels.sort_values("ts")
    wide = wide.sort_values("as_of")
    joined = pd.merge_asof(
        labels, wide, left_on="ts", right_on="as_of", by="entity_id", direction="backward"
    )
    joined = joined.dropna(subset=["as_of"])
    return joined[["entity_id", "ts", "as_of", *feature_names, "label"]].reset_index(drop=True)


def _write_artifact(model: Any) -> tuple[str, str]:
    artifact_dir = get_settings().artifact_dir
    artifact_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    buf = io.BytesIO()
    joblib.dump(model, buf)
    data = buf.getvalue()
    name = f"{secrets.token_hex(16)}.joblib"
    path = artifact_dir / name
    with open(path, "xb") as fh:  # never overwrite an existing file
        fh.write(data)
    path.chmod(0o600)
    return name, hashlib.sha256(data).hexdigest()


def train_model(
    db: Session, version: FeatureSetVersion, name: str, user_id: str | None
) -> ModelArtifact:
    df = build_training_frame(db, version)
    if len(df) < MIN_TRAINING_ROWS:
        raise ValueError(
            f"Need at least {MIN_TRAINING_ROWS} labeled rows with offline features "
            f"(have {len(df)}). Run offline materialization first."
        )
    y = df["label"].astype(int).to_numpy()
    if len(np.unique(y)) < 2:
        raise ValueError("Training labels contain a single class; cannot train a classifier")
    X = df[version.feature_names].to_numpy(dtype=float)

    stratify = y if np.bincount(y).min() >= 2 else None
    X_tr, X_te, y_tr, y_te = train_test_split(
        X, y, test_size=0.25, random_state=42, stratify=stratify
    )
    pipe = Pipeline(
        [("scaler", StandardScaler()), ("clf", LogisticRegression(max_iter=1000))]
    )
    pipe.fit(X_tr, y_tr)
    p_te = pipe.predict_proba(X_te)[:, 1]
    p_all = pipe.predict_proba(X)[:, 1]
    hist, _ = np.histogram(p_all, bins=SCORE_BINS)

    metrics: dict[str, Any] = {
        "n_train": int(len(y_tr)),
        "n_test": int(len(y_te)),
        "positive_rate": float(y.mean()),
        "accuracy": float(accuracy_score(y_te, (p_te >= 0.5).astype(int))),
        "auc": float(roc_auc_score(y_te, p_te)) if len(np.unique(y_te)) > 1 else None,
        "score_histogram": [int(c) for c in hist],
        "coefficients": dict(
            zip(
                version.feature_names,
                [float(c) for c in pipe.named_steps["clf"].coef_[0]],
                strict=True,
            )
        ),
    }
    artifact_file, sha = _write_artifact(pipe)
    model = ModelArtifact(
        name=name,
        version_id=version.id,
        feature_names=version.feature_names,
        artifact_file=artifact_file,
        sha256=sha,
        metrics=metrics,
        created_by=user_id,
        is_active=False,
    )
    db.add(model)
    db.flush()
    # If no model is active yet, this one becomes the active model.
    has_active = db.scalar(
        select(ModelArtifact.id).where(
            ModelArtifact.is_active.is_(True), ModelArtifact.id != model.id
        )
    )
    if not has_active:
        model.is_active = True
    db.commit()
    db.refresh(model)
    return model


def activate_model(db: Session, model: ModelArtifact) -> ModelArtifact:
    db.execute(update(ModelArtifact).values(is_active=False))
    model.is_active = True
    db.commit()
    db.refresh(model)
    return model


# --------------------------- safe loading --------------------------------- #
_cache: dict[tuple[int, str], Any] = {}
_cache_lock = threading.Lock()


class ArtifactIntegrityError(RuntimeError):
    pass


def _artifact_path(artifact_file: str) -> Path:
    if not _ARTIFACT_NAME.fullmatch(artifact_file):
        raise ArtifactIntegrityError("Invalid artifact name")
    base = get_settings().artifact_dir.resolve()
    path = (base / artifact_file).resolve()
    if path.parent != base:
        raise ArtifactIntegrityError("Artifact path escapes artifact directory")
    return path


def load_model(model: ModelArtifact) -> Any:
    key = (model.id, model.sha256)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    path = _artifact_path(model.artifact_file)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise ArtifactIntegrityError("Model artifact file is missing") from None
    if not secrets.compare_digest(hashlib.sha256(data).hexdigest(), model.sha256):
        raise ArtifactIntegrityError("Model artifact checksum mismatch; refusing to load")
    obj = joblib.load(io.BytesIO(data))  # bytes verified above
    with _cache_lock:
        _cache[key] = obj
    return obj
