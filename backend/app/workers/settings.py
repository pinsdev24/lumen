"""arq worker configuration. Start with: arq app.workers.settings.WorkerSettings"""

from typing import Any, ClassVar

from arq.connections import RedisSettings

from app.config import get_settings
from app.workers.pipeline import run_pipeline


class WorkerSettings:
    functions: ClassVar[list[Any]] = [run_pipeline]
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 60 * 30
