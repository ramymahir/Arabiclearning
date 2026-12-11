"""APScheduler (spec §8): daily run 05:00 Khartoum; refresh every 3 h between 07:00 and 23:00."""
from __future__ import annotations

import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from .config import settings
from .db import engine
from .run import run_pipeline

log = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    tz = settings().tz_display
    sched = BlockingScheduler(timezone=tz)
    sched.add_job(lambda: run_pipeline(engine(), "daily"), "cron", hour=5, minute=0, id="daily",
                  max_instances=1, coalesce=True, misfire_grace_time=1800)
    sched.add_job(lambda: run_pipeline(engine(), "refresh"), "cron", hour="7-22/3", minute=0, id="refresh",
                  max_instances=1, coalesce=True, misfire_grace_time=900)
    log.info("scheduler started (%s)", tz)
    sched.start()


if __name__ == "__main__":
    main()
