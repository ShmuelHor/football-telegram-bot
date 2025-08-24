from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.services.football_api import NO_MATCHES_MESSAGE, FootballAPI


def make_match(match_id, league, home, away, utc_date, status="TIMED", score=None):
    return {
        "id": match_id,
        "competition": {"name": league},
        "homeTeam": {"shortName": home, "name": home, "crest": ""},
        "awayTeam": {"shortName": away, "name": away, "crest": ""},
        "utcDate": utc_date,
        "status": status,
        "score": {"fullTime": score or {"home": None, "away": None}},
    }


@pytest.fixture
def api():
    return FootballAPI()


def test_utc_to_local_converts_to_israel_time(api):
    # Israel is UTC+2 in winter
    assert api.utc_to_local("2025-01-15T18:30:00Z") == "2025-01-15 20:30"


def test_utc_to_local_returns_input_when_invalid(api):
    assert api.utc_to_local("not-a-date") == "not-a-date"


def test_is_on_local_date_uses_local_day(api):
    # 23:00 UTC is already the next day in Israel
    match = make_match(1, "Serie A", "Inter", "Milan", "2025-01-15T23:00:00Z")
    assert api.is_on_local_date(match, "2025-01-16")
    assert not api.is_on_local_date(match, "2025-01-15")


def test_group_matches_by_league(api):
    matches = [
        make_match(1, "Serie A", "Inter", "Milan", "2025-01-15T18:00:00Z"),
        make_match(2, "Premier League", "Arsenal", "Chelsea", "2025-01-15T19:00:00Z"),
        make_match(3, "Serie A", "Roma", "Lazio", "2025-01-15T20:00:00Z"),
    ]
    grouped = api.group_matches_by_league(matches)
    assert set(grouped) == {"Serie A", "Premier League"}
    assert [m["id"] for m in grouped["Serie A"]] == [1, 3]


def test_sort_leagues_puts_known_leagues_first(api):
    grouped = {"Unknown Cup": [], "Serie A": [], "Premier League": []}
    assert [name for name, _ in api.sort_leagues(grouped)] == ["Premier League", "Serie A", "Unknown Cup"]


@pytest.mark.parametrize(
    "status, expected",
    [
        ("TIMED", "`20:00`"),
        ("IN_PLAY", "**LIVE**"),
        ("HALFTIME", "**HALF TIME**"),
        ("PAUSED", "**PAUSED**"),
        ("POSTPONED", "`(POSTPONED)`"),
    ],
)
def test_format_match_line_by_status(api, status, expected):
    match = make_match(1, "Serie A", "Inter", "Milan", "2025-01-15T18:00:00Z", status=status)
    line = api.format_match_line(match)
    assert expected in line
    assert "Inter" in line and "Milan" in line


def test_format_match_line_shows_final_score(api):
    match = make_match(
        1, "Serie A", "Inter", "Milan", "2025-01-15T18:00:00Z", status="FINISHED", score={"home": 2, "away": 1}
    )
    assert "`2-1`" in api.format_match_line(match)


def test_format_match_line_links_team_crest(api):
    match = make_match(1, "Serie A", "Inter", "Milan", "2025-01-15T18:00:00Z")
    match["homeTeam"]["crest"] = "https://crests.example/inter.png"
    assert "[Inter](https://crests.example/inter.png)" in api.format_match_line(match)


def test_build_daily_message_without_matches(api):
    assert api.build_daily_message([]) == NO_MATCHES_MESSAGE


def test_build_daily_message_groups_and_summarises(api):
    now = datetime(2025, 1, 15, 9, 0, tzinfo=ZoneInfo("Asia/Jerusalem"))
    matches = [
        make_match(1, "Serie A", "Inter", "Milan", "2025-01-15T19:00:00Z"),
        make_match(2, "Premier League", "Arsenal", "Chelsea", "2025-01-15T18:00:00Z"),
        make_match(3, "Serie A", "Roma", "Lazio", "2025-01-15T17:00:00Z"),
    ]
    message = api.build_daily_message(matches, now=now)

    assert "Wednesday, 15/01/2025" in message
    assert message.index("Premier League") < message.index("Serie A")
    assert "**Serie A** `(2 matches)`" in message
    assert message.index("Roma") < message.index("Inter")
    assert "Total matches: `3`" in message
    assert "Leagues: `2`" in message


async def test_get_matches_merges_teams_and_removes_duplicates(api, monkeypatch):
    shared = make_match(10, "Serie A", "Inter", "Milan", "2025-01-15T18:00:00Z")
    by_team = {
        86: [shared, make_match(11, "Primera Division", "Real Madrid", "Getafe", "2025-01-15T20:00:00Z")],
        81: [shared],
    }

    async def fake_fetch(team_id, start_date, end_date):
        return by_team[team_id]

    monkeypatch.setattr(api, "fetch_matches_for_team", fake_fetch)
    matches = await api.get_matches("2025-01-15", "2025-01-15", [86, 81])
    assert [m["id"] for m in matches] == [10, 11]


async def test_get_matches_ignores_a_failing_team(api, monkeypatch):
    async def fake_fetch(team_id, start_date, end_date):
        if team_id == 81:
            raise RuntimeError("boom")
        return [make_match(1, "Serie A", "Inter", "Milan", "2025-01-15T18:00:00Z")]

    monkeypatch.setattr(api, "fetch_matches_for_team", fake_fetch)
    matches = await api.get_matches("2025-01-15", "2025-01-15", [86, 81])
    assert len(matches) == 1


async def test_build_schedule_message_returns_none_without_matches(api, monkeypatch):
    async def fake_get_matches(start_date, end_date, team_ids):
        return []

    monkeypatch.setattr(api, "get_matches", fake_get_matches)
    assert await api.build_schedule_message("2025-01-15", "2025-01-22", [86]) is None


async def test_build_schedule_message_lists_matches_in_order(api, monkeypatch):
    async def fake_get_matches(start_date, end_date, team_ids):
        return [
            make_match(2, "Primera Division", "Real Madrid", "Getafe", "2025-01-18T20:00:00Z"),
            make_match(1, "Primera Division", "Sevilla", "Real Madrid", "2025-01-15T20:00:00Z"),
        ]

    monkeypatch.setattr(api, "get_matches", fake_get_matches)
    message = await api.build_schedule_message("2025-01-15", "2025-01-22", [86])
    assert message.startswith("Upcoming matches (2025-01-15 to 2025-01-22):")
    assert message.index("Sevilla") < message.index("Getafe")
    assert "Date: 2025-01-15" in message
