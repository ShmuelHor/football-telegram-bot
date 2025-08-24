from __future__ import annotations

import logging

from telegram import Bot
from telegram.error import TelegramError

from ..core import config

logger = logging.getLogger("football_bot")

bot = Bot(token=config.TELEGRAM_API_TOKEN)


async def send_message(text: str) -> bool:
    """Send a Markdown message to the configured chat. Returns False if Telegram rejects it."""
    try:
        await bot.send_message(
            chat_id=config.TELEGRAM_CHAT_ID,
            text=text,
            parse_mode="Markdown",
            disable_web_page_preview=False,
        )
    except TelegramError as e:
        logger.error("Failed to send Telegram message: %s", e)
        return False
    logger.info("Telegram message sent")
    return True
