"""Celery worker entrypoint.

Run with:  celery -A app.worker worker --loglevel=info
"""

from celery import Celery

from app.config import get_settings

settings = get_settings()
if not settings.redis_url:
    raise RuntimeError("REDIS_URL must be set to run the Celery worker")

celery_app = Celery("veristack", broker=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",  # never pickle task payloads
    accept_content=["json"],
    result_serializer="json",
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_time_limit=60 * 30,
    task_soft_time_limit=60 * 25,
    broker_connection_retry_on_startup=True,
)


@celery_app.task(name="veristack.run_job")
def run_job_task(job_id: int) -> None:
    from app.services.jobs import run_job

    run_job(int(job_id))
