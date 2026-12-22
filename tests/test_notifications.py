import logging
from unittest.mock import MagicMock, AsyncMock

import pytest
from aiogram.exceptions import TelegramAPIError

from worker.notifications import update_message_text


@pytest.mark.asyncio
async def test_update_message_text_success():
    bot = MagicMock()
    bot.edit_message_text = AsyncMock()
    await update_message_text(bot, chat_id=1, message_id=2, text="test")
    bot.edit_message_text.assert_awaited_once_with(chat_id=1, message_id=2, text="test")


@pytest.mark.asyncio
async def test_update_message_text_telegram_error(caplog):
    bot = MagicMock()
    bot.edit_message_text = AsyncMock(side_effect=TelegramAPIError(method=MagicMock(), message="Bad Request"))
    with caplog.at_level(logging.WARNING):
        await update_message_text(bot, chat_id=1, message_id=2, text="test")

    bot.edit_message_text.assert_awaited_once_with(chat_id=1, message_id=2, text="test")
    assert "Не удалось изменить сообщение бота" in caplog.text
    assert "Bad Request" in caplog.text
