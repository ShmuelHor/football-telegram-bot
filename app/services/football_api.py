from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import httpx

from ..core import config

logger = logging.getLogger("football_bot")

UTC = ZoneInfo("UTC")
API_DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# Leagues appear in this order in the daily digest; any other league goes last.
LEAGUE_PRIORITY = {
    "Premier League": 1,
    "Primera Division": 2,
    "Serie A": 3,
    "Bundesliga": 4,
    "Ligue 1": 5,
    "Eredivisie": 6,
    "Primeira Liga": 7,
    "Campeonato Brasileiro Série A": 8,
}

LEAGUE_ICONS = {
    "Premier League": "🏴",
    "Primera Division": "🇪🇸",
    "Serie A": "🇮🇹",
    "Bundesliga": "🇩🇪",
    "Ligue 1": "🇫🇷",
    "Eredivisie": "🇳🇱",
    "Primeira Liga": "🇵🇹",
    "Campeonato Brasileiro Série A": "🇧🇷",
}

DEFAULT_ICON = "⚽"
NO_MATCHES_MESSAGE = "⚽ No matches scheduled for today"
SEPARATOR = "━" * 45
LEAGUE_SEPARATOR = "┈" * 42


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

    async def fetch_all_matches(self) -> List[Dict]:
        """Return every match the API currently exposes."""
        assert self.client is not None
        resp = await self.client.get(f"{config.FOOTBALL_API_URL}/matches", headers=self._headers)
        resp.raise_for_status()
        return resp.json().get("matches", [])

    # Helpers

    def utc_to_local(self, utc_iso: str) -> str:
        """Convert an API timestamp to local 'YYYY-MM-DD HH:MM'. Returns the input if it can't be parsed."""
        try:
            dt_utc = datetime.strptime(utc_iso, API_DATE_FORMAT).replace(tzinfo=UTC)
        except (TypeError, ValueError):
            return utc_iso
        return dt_utc.astimezone(self.tz).strftime("%Y-%m-%d %H:%M")

    def is_on_local_date(self, match: Dict, date: str) -> bool:
        """True if the match kicks off on the given local date (YYYY-MM-DD)."""
        return self.utc_to_local(match.get("utcDate", ""))[:10] == date

    @staticmethod
    def group_matches_by_league(matches: List[Dict]) -> Dict[str, List[Dict]]:
        grouped: Dict[str, List[Dict]] = defaultdict(list)
        for match in matches:
            grouped[match.get("competition", {}).get("name", "Unknown League")].append(match)
        return dict(grouped)

    @staticmethod
    def sort_leagues(grouped: Dict[str, List[Dict]]) -> List[Tuple[str, List[Dict]]]:
        return sorted(grouped.items(), key=lambda item: LEAGUE_PRIORITY.get(item[0], 99))

    @staticmethod
    def get_league_icon(league_name: str) -> str:
        return LEAGUE_ICONS.get(league_name, DEFAULT_ICON)

    # Formatting

    def format_match_line(self, match: Dict) -> str:
        """One line of the daily digest, based on the match status."""
        home = match.get("homeTeam", {})
        away = match.get("awayTeam", {})
        home_name = home.get("shortName", "Unknown")
        away_name = away.get("shortName", "Unknown")
        home_display = f"[{home_name}]({home['crest']})" if home.get("crest") else home_name
        away_display = f"[{away_name}]({away['crest']})" if away.get("crest") else away_name

        status = match.get("status", "UNKNOWN")
        local_time = self.utc_to_local(match.get("utcDate", ""))
        time_part = local_time.split(" ")[1] if " " in local_time else local_time

        if status == "FINISHED":
            score = match.get("score", {}).get("fullTime", {})
            return f"    ⚽ {home_display} `{score.get('home', 0)}-{score.get('away', 0)}` {away_display} ✅"
        if status == "TIMED":
            return f"    🕐 `{time_part}` │ {home_display} **VS** {away_display}"
        if status == "IN_PLAY":
            return f"    🔴 **LIVE** │ {home_display} **VS** {away_display}"
        if status in ("HALFTIME", "PAUSED"):
            label = "HALF TIME" if status == "HALFTIME" else "PAUSED"
            return f"    ⏸️ **{label}** │ {home_display} **VS** {away_display}"
        return f"    📅 {home_display} **VS** {away_display} `({status})`"

    def build_daily_message(self, matches: List[Dict], now: Optional[datetime] = None) -> str:
        """Daily digest: matches grouped by league, followed by a summary."""
        if not matches:
            return NO_MATCHES_MESSAGE

        now = now or datetime.now(self.tz)
        matches = sorted(matches, key=lambda m: m.get("utcDate", ""))
        grouped = self.group_matches_by_league(matches)

        parts = [
            "⚽🏆 **TODAY'S FOOTBALL MATCHES** 🏆⚽",
            f"📅 *{now.strftime('%A, %d/%m/%Y')}* │ 🇮🇱 Israel Time",
            SEPARATOR,
            "",
        ]
        for index, (league_name, league_matches) in enumerate(self.sort_leagues(grouped)):
            if index > 0:
                parts.append(LEAGUE_SEPARATOR)
            parts.append(
                f"{self.get_league_icon(league_name)} **{league_name}** `({len(league_matches)} matches)`"
            )
            parts.extend(self.format_match_line(match) for match in league_matches)
            parts.append("")

        parts.extend([
            SEPARATOR,
            "📊 **SUMMARY:**",
            f"🏟️ Total matches: `{len(matches)}`",
            f"🏆 Leagues: `{len(grouped)}`",
            f"⏰ Updated: `{now.strftime('%H:%M')}`",
            "",
            "🔔 *Next update tomorrow at 09:00*",
        ])
        return "\n".join(parts)

    async def build_daily_matches_message(self) -> str:
        """Fetch today's matches (local time) and build the daily digest."""
        today = datetime.now(self.tz).strftime("%Y-%m-%d")
        try:
            all_matches = await self.fetch_all_matches()
        except httpx.HTTPStatusError as e:
            logger.error("Football API returned %s", e.response.status_code)
            return "⚽ Error fetching today's matches"
        except httpx.RequestError as e:
            logger.error("Could not reach the football API: %s", e)
            return "⚽ Error connecting to football API"

        today_matches = [m for m in all_matches if self.is_on_local_date(m, today)]
        logger.info("Found %d matches for %s", len(today_matches), today)
        return self.build_daily_message(today_matches)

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
