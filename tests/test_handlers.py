from asyncio import Queue
from unittest.mock import MagicMock, AsyncMock, call

import pytest
from aiogram.exceptions import TelegramAPIError

from bot.handlers import swap, common
from bot.jobs import Job
from bot.keyboards import build_mode_keyboard, build_start_keyboard
from bot.settings import MAX_VIDEO_SIZE, MAX_VIDEO_DURATION
from bot.states import SwapForm


@pytest.fixture
def fake_state() -> MagicMock:
    state = MagicMock()
    state.update_data = AsyncMock()
    state.set_state = AsyncMock()
    state.clear = AsyncMock()
    state.get_state = AsyncMock()
    state.get_data = AsyncMock()
    return state


@pytest.fixture
def fake_message() -> MagicMock:
    message = MagicMock()
    message.answer = AsyncMock()
    return message


@pytest.mark.asyncio
async def test_video_handler_too_large(fake_message, fake_state):
    fake_message.video.file_size = MAX_VIDEO_SIZE + 1
    fake_message.video.duration = MAX_VIDEO_DURATION - 1

    await swap.video_handler(fake_message, fake_state)

    fake_message.answer.assert_awaited_once()
    assert "Размер видео превышает допустимое значение" in fake_message.answer.call_args.args[0]
    fake_state.update_data.assert_not_awaited()
    fake_state.set_state.assert_not_awaited()


@pytest.mark.asyncio
async def test_video_handler_too_long(fake_message, fake_state):
    fake_message.video.file_size = MAX_VIDEO_SIZE - 1
    fake_message.video.duration = MAX_VIDEO_DURATION + 1

    await swap.video_handler(fake_message, fake_state)

    fake_message.answer.assert_awaited_once()
    assert "Длительность видео превышает допустимое значение" in fake_message.answer.call_args.args[0]
    fake_state.update_data.assert_not_awaited()
    fake_state.set_state.assert_not_awaited()


@pytest.mark.asyncio
async def test_video_handler_success(fake_message, fake_state):
    fake_message.video.file_size = MAX_VIDEO_SIZE - 1
    fake_message.video.duration = MAX_VIDEO_DURATION - 1
    fake_message.video.file_id = "video_123"

    await swap.video_handler(fake_message, fake_state)

    fake_message.answer.assert_awaited_once_with("Видео принято, выберите режим наложения лиц",
                                                 reply_markup=build_mode_keyboard())
    fake_state.update_data.assert_awaited_once_with(video_file_id="video_123")
    fake_state.set_state.assert_awaited_once_with(SwapForm.waiting_mode)


@pytest.mark.asyncio
async def test_cancel_handler_active_state(fake_message, fake_state):
    fake_state.get_state.return_value = SwapForm.waiting_video

    await common.cancel_handler(fake_message, fake_state)

    fake_state.clear.assert_awaited_once()
    fake_message.answer.assert_awaited_once_with("Отменено", reply_markup=build_start_keyboard())


@pytest.mark.asyncio
async def test_cancel_handler_empty_state(fake_message, fake_state):
    fake_state.get_state.return_value = None

    await common.cancel_handler(fake_message, fake_state)

    fake_state.clear.assert_not_awaited()
    fake_message.answer.assert_awaited_once_with("Отменять нечего", reply_markup=build_start_keyboard())


@pytest.fixture
def fake_callback() -> MagicMock:
    callback = MagicMock()
    callback.answer = AsyncMock()
    callback.message.chat.id = 100
    callback.message.answer = AsyncMock(side_effect=[MagicMock(message_id=150), MagicMock(message_id=200)])
    callback.message.delete = AsyncMock()
    return callback


@pytest.mark.asyncio
async def test_confirm_handler_success(fake_callback, fake_state):
    fake_state.get_data.return_value = {"photo_file_id": "photo123", "video_file_id": "video123",
                                        "mode": "many"}
    queue = Queue()

    await swap.confirm_handler(fake_callback, fake_state, queue)

    fake_callback.answer.assert_awaited_once()
    fake_callback.message.delete.assert_awaited_once()
    fake_callback.message.answer.assert_has_awaits([call("Задание добавлено в очередь.", reply_markup=build_start_keyboard()),
                                                    call("Позиция в очереди ожидания: 1")])

    fake_state.clear.assert_awaited_once()
    assert queue.qsize() == 1
    assert queue.get_nowait() == Job(photo_file_id="photo123", video_file_id="video123", mode="many",
                                     chat_id=100, message_id=200)


@pytest.mark.asyncio
async def test_confirm_handler_second_message_send_fail(fake_callback, fake_state):
    fake_state.get_data.return_value = {"photo_file_id": "photo123", "video_file_id": "video123",
                                        "mode": "many"}
    fake_callback.message.answer = AsyncMock(side_effect=[MagicMock(message_id=150),
                                                          TelegramAPIError(method=MagicMock(), message="Error")])
    queue = Queue()

    await swap.confirm_handler(fake_callback, fake_state, queue)

    fake_callback.answer.assert_awaited_once()
    fake_callback.message.delete.assert_awaited_once()
    fake_state.clear.assert_awaited_once()
    assert queue.qsize() == 1
    assert queue.get_nowait() == Job(photo_file_id="photo123", video_file_id="video123", mode="many",
                                     chat_id=100, message_id=None)


@pytest.mark.asyncio
async def test_confirm_handler_send_fail(fake_callback, fake_state):
    fake_callback.message.answer.side_effect = TelegramAPIError(method=MagicMock(), message="Error")
    queue = Queue()

    await swap.confirm_handler(fake_callback, fake_state, queue)

    fake_callback.message.delete.assert_not_awaited()
    fake_state.clear.assert_not_awaited()
    assert queue.qsize() == 0
