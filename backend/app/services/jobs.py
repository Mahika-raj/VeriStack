"""Background jobs: run inline (JOBS_EAGER=true) or on a Celery worker."""

import logging
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_sessionmaker
from app.models import Job
from app.services import materialize, training, verification
from app.services.registry import get_version
from app.sql_safety import SqlSafetyError
from app.timeutil import now_utc

log = logging.getLogger(__name__)

JOB_KINDS = ("offline", "online", "train", "consistency")


def create_job(db: Session, kind: str, params: dict[str, Any], user_id: str | None) -> Job:
    if kind not in JOB_KINDS:
        raise ValueError(f"Unknown job kind: {kind}")
    job = Job(kind=kind, status="queued", params=params, created_by=user_id)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def _execute(db: Session, job: Job) -> dict[str, Any]:
    p = job.params
    version = get_version(db, int(p["version_id"]))
    if job.kind == "offline":
        as_of = [datetime.fromisoformat(t) for t in p.get("as_of") or []] or None
        return materialize.materialize_offline(db, version, as_of)
    if job.kind == "online":
        as_of_s = p.get("as_of")
        return materialize.materialize_online(
            db, version, datetime.fromisoformat(as_of_s) if as_of_s else None
        )
    if job.kind == "train":
        model = training.train_model(db, version, p["name"], job.created_by)
        return {"model_id": model.id, "metrics": model.metrics}
    if job.kind == "consistency":
        report = verification.run_consistency_check(db, version)
        return {"report_id": report.id, "overall_mismatch_rate": report.overall_mismatch_rate}
    raise ValueError(f"Unknown job kind: {job.kind}")


def run_job(job_id: int) -> None:
    db = get_sessionmaker()()
    try:
        job = db.get(Job, job_id)
        if job is None or job.status not in ("queued",):
            return
        job.status = "running"
        db.commit()
        try:
            result = _execute(db, job)
        except (SqlSafetyError, ValueError, LookupError) as exc:
            db.rollback()
            job.status, job.error = "failed", str(exc)[:1000]
        except Exception:
            db.rollback()
            log.exception("Job %s failed", job_id)
            job.status, job.error = "failed", "Internal error (see server logs)"
        else:
            job.status, job.result = "succeeded", result
        job.finished_at = now_utc()
        db.commit()
    finally:
        db.close()


def dispatch(job: Job) -> None:
    if get_settings().jobs_eager:
        run_job(job.id)
    else:
        from app.worker import run_job_task

        run_job_task.delay(job.id)
