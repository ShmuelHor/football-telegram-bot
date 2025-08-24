from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Dict, List, Optional
from zoneinfo import ZoneInfo

import httpx

from ..core import config

logger = logging.getLogger("football_bot")

UTC = ZoneInfo("UTC")
API_DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class FootballAPI:
    """Client for the football-data.org v4 API and builder of the Telegram messages."""

    def __init__(self) -> None:
        self.client: Optional[httpx.AsyncClient] = None
        self.tz = ZoneInfo(config.TIMEZONE)

    async def startup(self) -> None:
        self.client = httpx.AsyncClient(follow_redirects=True, timeout=15)

    async def shutdown(self) -> None:
        if self.client:
            await self.client.aclose()

    @property
    def _headers(self) -> Dict[str, str]:
        return {"X-Auth-Token": config.FOOTBALL_API_KEY or ""}

    # Fetching

    async def fetch_matches_for_team(self, team_id: int, start_date: str, end_date: str) -> List[Dict]:
        """Return one team's matches between two dates (YYYY-MM-DD), or an empty list on error."""
        assert self.client is not None
        url = f"{config.FOOTBALL_API_URL}/teams/{team_id}/matches"
        params = {"dateFrom": start_date, "dateTo": end_date}
        try:
            resp = await self.client.get(url, headers=self._headers, params=params)
            resp.raise_for_status()
            return resp.json().get("matches", [])
        except httpx.HTTPStatusError as e:
            logger.error("Status error for team %s: %s", team_id, e.response.status_code)
        except httpx.RequestError as e:
            logger.error("Request error for team %s: %s", team_id, e)
        return []

    async def get_matches(self, start_date: str, end_date: str, team_ids: List[int]) -> List[Dict]:
        """Fetch matches for several teams concurrently, without duplicates."""
        results = await asyncio.gather(
            *(self.fetch_matches_for_team(tid, start_date, end_date) for tid in team_ids),
            return_exceptions=True,
        )
        seen: set = set()
        unique: List[Dict] = []
        for result in results:
            if not isinstance(result, list):
                continue
            for match in result:
                match_id = match.get("id")
                if match_id and match_id not in seen:
                    seen.add(match_id)
                    unique.append(match)
        return unique

    # Helpers

    def utc_to_local(self, utc_iso: str) -> str:
        """Convert an API timestamp to local 'YYYY-MM-DD HH:MM'. Returns the input if it can't be parsed."""
        try:
            dt_utc = datetime.strptime(utc_iso, API_DATE_FORMAT).replace(tzinfo=UTC)
        except (TypeError, ValueError):
            return utc_iso
        return dt_utc.astimezone(self.tz).strftime("%Y-%m-%d %H:%M")

    # Formatting

    def format_schedule_entry(self, match: Dict) -> str:
        home = match.get("homeTeam", {}).get("name", "")
        away = match.get("awayTeam", {}).get("name", "")
        competition = match.get("competition", {}).get("name", "")
        date_part, _, time_part = self.utc_to_local(match.get("utcDate", "")).partition(" ")
        return "\n".join([
            "-" * 34,
            f"Competition: {competition}",
            f"{home} vs {away}",
            f"Date: {date_part}",
            f"Time: {time_part}",
        ]) + "\n"

    async def build_schedule_message(self, start_date: str, end_date: str, team_ids: List[int]) -> Optional[str]:
        """Schedule of the tracked teams between two dates, or None if they don't play."""
        matches = await self.get_matches(start_date, end_date, team_ids)
        if not matches:
            return None
        matches.sort(key=lambda m: m.get("utcDate", ""))
        header = f"Upcoming matches ({start_date} to {end_date}):\n"
        return header + "".join(self.format_schedule_entry(m) for m in matches)
