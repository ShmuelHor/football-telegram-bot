# Football Telegram Bot

A Python service that sends a daily football match digest to Telegram.

Every morning it pulls the day's fixtures from the [football-data.org](https://www.football-data.org/) API, groups them by league and posts one formatted message to a Telegram chat. On Sundays it also sends the week's schedule for a chosen set of teams.

## Features

- Daily digest at 09:00 and a weekly schedule on Sunday, scheduled with APScheduler
- Async HTTP client (httpx); teams are fetched concurrently and duplicate matches are removed
- Matches grouped and ordered by league, kickoff times converted to local time, live and final scores shown by match status
- Small REST API (FastAPI) to preview or send the digest and to check when the jobs run next
- Configuration through environment variables, unit tests with pytest and a Docker image

## Project structure

```
app/
  api/routes.py                  REST endpoints
  core/config.py                 settings from environment variables
  core/logging_config.py         logging setup
  services/football_api.py       football-data.org client and message formatting
  services/telegram_service.py   Telegram sender
  scheduler.py                   daily and weekly jobs
tests/                           unit tests (no network calls)
main.py                          app entry point and lifespan
```

## Getting started

```bash
cp .env.example .env    # fill in your tokens
pip install -r requirements.txt
python main.py
```

Or with Docker:

```bash
docker build -t football-telegram-bot .
docker run --env-file .env -p 3003:3003 football-telegram-bot
```

| Variable | Description |
|---|---|
| `TELEGRAM_API_TOKEN` | Bot token from @BotFather |
| `TELEGRAM_CHAT_ID` | Chat that receives the messages |
| `FOOTBALL_DATA_TOKEN` | API token from football-data.org |
| `TEAM_IDS` | Team IDs for the weekly schedule, comma separated (default `86`) |
| `TIMEZONE` | Default `Asia/Jerusalem` |
| `PORT` | Default `3003` |

## API

| Method | Path | Description |
|---|---|---|
| GET | `/` | Health check |
| GET | `/matches/today` | Today's matches of the tracked teams |
| GET | `/matches/upcoming?days=7` | Upcoming matches of the tracked teams (1 to 14 days) |
| GET | `/digest/preview` | The daily digest, without sending it |
| POST | `/digest/send` | Send the daily digest now |
| GET | `/scheduler` | Next run time of each job |

Interactive docs are available at `/docs` while the app is running.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

## Tech stack

Python, FastAPI, Uvicorn, httpx, APScheduler, python-telegram-bot, pytest, Docker
