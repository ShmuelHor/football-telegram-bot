from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Request

from ..core import config
from ..services.football_api import FootballAPI
from ..services.telegram_service import send_message

router = APIRouter()


def get_api(request: Request) -> FootballAPI:
    return request.app.state.football_api


def _today() -> datetime:
    return datetime.now(ZoneInfo(config.TIMEZONE))


@router.get("/")
async def root() -> dict:
    return {"status": "ok", "tracked_teams": config.TEAM_IDS}


@router.get("/matches/today")
async def today_matches(request: Request) -> dict:
    """Today's matches of the tracked teams."""
    today = _today().strftime("%Y-%m-%d")
    matches = await get_api(request).get_matches(today, today, config.TEAM_IDS)
    return {"date": today, "count": len(matches), "matches": matches}


@router.get("/matches/upcoming")
async def upcoming_matches(request: Request, days: int = Query(7, ge=1, le=14)) -> dict:
    """Matches of the tracked teams in the next `days` days."""
    start_dt = _today()
    start = start_dt.strftime("%Y-%m-%d")
    end = (start_dt + timedelta(days=days)).strftime("%Y-%m-%d")
    matches = await get_api(request).get_matches(start, end, config.TEAM_IDS)
    return {"from": start, "to": end, "count": len(matches), "matches": matches}


@router.get("/digest/preview")
async def preview_daily_digest(request: Request) -> dict:
    """The daily digest as it would be sent now, without sending it."""
    return {"message": await get_api(request).build_daily_matches_message()}


@router.post("/digest/send")
async def send_daily_digest(request: Request) -> dict:
    """Send the daily digest to Telegram now."""
    message = await get_api(request).build_daily_matches_message()
    if not await send_message(message):
        raise HTTPException(status_code=502, detail="Telegram rejected the message")
    return {"status": "sent"}


@router.get("/scheduler")
async def scheduler_status(request: Request) -> dict:
    """Next run time of each scheduled job."""
    scheduler = getattr(request.app.state, "scheduler", None)
    next_runs: Optional[dict] = scheduler.next_runs() if scheduler else None
    return {"timezone": config.TIMEZONE, "now": _today().strftime("%Y-%m-%d %H:%M:%S"), "next_runs": next_runs}
