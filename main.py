from __future__ import annotations

from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI

from app.api.routes import router
from app.core import config
from app.core.logging_config import setup_logging
from app.scheduler import FootballScheduler
from app.services.football_api import FootballAPI
from app.services.telegram_service import send_message

logger = setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    api = FootballAPI()
    await api.startup()
    scheduler = FootballScheduler(api)
    scheduler.start()
    app.state.football_api = api
    app.state.scheduler = scheduler
    logger.info("Application started")

    if not await send_message("🟢 Football bot is up and running."):
        logger.warning("Could not send the startup message to Telegram")

    yield

    scheduler.shutdown()
    await api.shutdown()
    logger.info("Application stopped")


app = FastAPI(title=config.APP_TITLE, version=config.APP_VERSION, lifespan=lifespan)
app.include_router(router)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=config.PORT)
