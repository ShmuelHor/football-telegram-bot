from __future__ import annotations

import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from .core import config
from .services.football_api import FootballAPI
from .services.telegram_service import send_message

logger = logging.getLogger("football_bot")

DAILY_HOUR = 9
WEEKLY_DAY = "sun"


class FootballScheduler:
    """Daily digest of all matches and a weekly schedule of the tracked teams."""

    def __init__(self, api: FootballAPI) -> None:
        self.api = api
        self.tz = ZoneInfo(config.TIMEZONE)
        self.scheduler = AsyncIOScheduler(timezone=self.tz)

    def start(self) -> None:
        self.scheduler.add_job(
            self.send_daily_digest, CronTrigger(hour=DAILY_HOUR, minute=0, timezone=self.tz), id="daily"
        )
        self.scheduler.add_job(
            self.send_weekly_schedule,
            CronTrigger(day_of_week=WEEKLY_DAY, hour=DAILY_HOUR, minute=5, timezone=self.tz),
            id="weekly",
        )
        self.scheduler.start()
        logger.info("Scheduler started")

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)

    def next_runs(self) -> dict:
        return {
            job.id: job.next_run_time.strftime("%Y-%m-%d %H:%M:%S") if job.next_run_time else None
            for job in self.scheduler.get_jobs()
        }

    async def send_daily_digest(self) -> None:
        message = await self.api.build_daily_matches_message()
        await send_message(message)

    async def send_weekly_schedule(self) -> None:
        now = datetime.now(self.tz)
        start = now.strftime("%Y-%m-%d")
        end = (now + timedelta(days=7)).strftime("%Y-%m-%d")
        message = await self.api.build_schedule_message(start, end, config.TEAM_IDS)
        if message:
            await send_message(message)
        else:
            logger.info("No matches for the tracked teams this week")
