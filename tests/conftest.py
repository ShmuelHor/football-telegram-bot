import os

# The config module requires these at import time; tests never call the real services.
os.environ.setdefault("TELEGRAM_API_TOKEN", "123456:test-token")
os.environ.setdefault("TELEGRAM_CHAT_ID", "1")
os.environ.setdefault("FOOTBALL_DATA_TOKEN", "test-token")
os.environ.setdefault("TEAM_IDS", "86,81")
os.environ.setdefault("TIMEZONE", "Asia/Jerusalem")
