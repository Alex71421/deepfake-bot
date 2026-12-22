import logging
from unittest.mock import MagicMock, AsyncMock, call

import pytest
from aiogram.exceptions import TelegramAPIError
from redis import RedisError

from bot.handlers import swap, common
from bot.keyboards import build_mode_keyboard, build_start_keyboard, build_cancel_keyboard
from bot.settings import MAX_VIDEO_SIZE, MAX_VIDEO_DURATION
from bot.states import SwapForm
from shared.job import Job
from shared.settings import MAX_JOBS_COUNT_PER_USER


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
    message.chat.id = 200
    return message


@pytest.fixture
def fake_callback() -> MagicMock:
    callback = MagicMock()
    callback.answer = AsyncMock()
    callback.message.chat.id = 100
    callback.message.answer = AsyncMock(side_effect=[MagicMock(message_id=150), MagicMock(message_id=200)])
    callback.message.delete = AsyncMock()
    return callback


@pytest.fixture
def fake_redis_queue() -> MagicMock:
    redis_queue = MagicMock()
    redis_queue.enqueue = AsyncMock()
    redis_queue.size = AsyncMock(return_value=0)
    return redis_queue


@pytest.fixture
def fake_redis_controller() -> MagicMock:
    redis_controller = MagicMock()
    redis_controller.increase_user_job_count = AsyncMock(return_value=True)
    redis_controller.decrease_user_job_count = AsyncMock(return_value=True)
    redis_controller.user_can_add_job = AsyncMock(return_value=True)
    redis_controller.is_alive = AsyncMock(return_value=True)
    return redis_controller


@pytest.mark.asyncio
async def test_new_handler_success(fake_message, fake_state, fake_redis_controller):
    await swap.new_handler(fake_message, fake_state, fake_redis_controller)

    fake_state.clear.assert_awaited_once()
    fake_redis_controller.user_can_add_job.assert_awaited_once_with(200)

    fake_state.set_state.assert_awaited_once_with(SwapForm.waiting_face)
    fake_message.answer.assert_awaited_once_with("Пришлите фото с лицом", reply_markup=build_cancel_keyboard())


@pytest.mark.asyncio
async def test_new_handler_fail(fake_message, fake_state, fake_redis_controller):
    fake_redis_controller.user_can_add_job = AsyncMock(return_value=False)
    await swap.new_handler(fake_message, fake_state, fake_redis_controller)

    fake_state.clear.assert_awaited_once()
    fake_redis_controller.user_can_add_job.assert_awaited_once_with(200)

    fake_state.set_state.assert_not_awaited()
    fake_message.answer.assert_awaited_once_with(
        f"Превышен лимит добавления задач в очередь: {MAX_JOBS_COUNT_PER_USER}\n"
        f"Попробуйте добавить задачу после обработки одной из предыдущих",
        reply_markup=build_start_keyboard())


@pytest.mark.asyncio
async def test_new_handler_redis_error(fake_message, fake_state, fake_redis_controller, caplog):
    fake_redis_controller.user_can_add_job = AsyncMock(side_effect=RedisError("Connection Error"))

    with caplog.at_level(logging.ERROR):
        await swap.new_handler(fake_message, fake_state, fake_redis_controller)

    fake_state.clear.assert_awaited_once()
    fake_redis_controller.user_can_add_job.assert_awaited_once_with(200)

    assert "REDIS не смог узнать сколько активных задач у пользователя:" in caplog.text
    fake_state.set_state.assert_not_awaited()
    fake_message.answer.assert_not_awaited()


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


@pytest.mark.asyncio
async def test_confirm_handler_success(fake_callback, fake_state, fake_redis_queue,
                                       fake_redis_controller):
    fake_state.get_data.return_value = {"photo_file_id": "photo123", "video_file_id": "video123",
                                        "mode": "many"}

    await swap.confirm_handler(fake_callback, fake_state, fake_redis_queue, fake_redis_controller)

    fake_callback.answer.assert_awaited_once()
    fake_callback.message.delete.assert_awaited_once()
    fake_callback.message.answer.assert_has_awaits(
        [call("Задание добавлено в очередь.", reply_markup=build_start_keyboard()),
         call("Позиция в очереди ожидания: 1")])

    fake_state.clear.assert_awaited_once()
    fake_redis_controller.increase_user_job_count.assert_awaited_once_with(100)
    fake_redis_controller.is_alive.assert_awaited_once()
    fake_redis_queue.enqueue.assert_awaited_once_with(Job("photo123", "video123", "many", 100, 200))
    fake_redis_queue.size.assert_awaited_once()
    fake_redis_controller.decrease_user_job_count.assert_not_awaited()


@pytest.mark.asyncio
async def test_confirm_handler_second_message_send_fail(fake_callback, fake_state, fake_redis_queue,
                                                        fake_redis_controller):
    fake_state.get_data.return_value = {"photo_file_id": "photo123", "video_file_id": "video123",
                                        "mode": "many"}
    fake_callback.message.answer = AsyncMock(side_effect=[MagicMock(message_id=150),
                                                          TelegramAPIError(method=MagicMock(), message="Error")])

    await swap.confirm_handler(fake_callback, fake_state, fake_redis_queue, fake_redis_controller)

    fake_callback.answer.assert_awaited_once()
    fake_callback.message.delete.assert_awaited_once()
    fake_state.clear.assert_awaited_once()
    fake_redis_controller.increase_user_job_count.assert_awaited_once_with(100)
    fake_redis_controller.is_alive.assert_awaited_once()
    fake_redis_queue.enqueue.assert_awaited_once_with(Job("photo123", "video123", "many", 100, None))
    fake_redis_queue.size.assert_awaited_once()
    fake_redis_controller.decrease_user_job_count.assert_not_awaited()


@pytest.mark.asyncio
async def test_confirm_handler_send_fail(fake_callback, fake_state, fake_redis_queue,
                                         fake_redis_controller):
    fake_state.get_data.return_value = {"photo_file_id": "photo123", "video_file_id": "video123",
                                        "mode": "many"}
    fake_callback.message.answer.side_effect = TelegramAPIError(method=MagicMock(), message="Error")

    await swap.confirm_handler(fake_callback, fake_state, fake_redis_queue, fake_redis_controller)

    fake_callback.answer.assert_awaited_once()
    fake_callback.message.delete.assert_awaited_once()
    fake_redis_controller.increase_user_job_count.assert_awaited_once_with(100)

    fake_redis_controller.is_alive.assert_not_awaited()
    fake_redis_queue.enqueue.assert_not_awaited()
    fake_redis_queue.size.assert_not_awaited()
    fake_redis_controller.decrease_user_job_count.assert_awaited_once_with(100)


@pytest.mark.asyncio
async def test_confirm_handler_queue_limit(fake_callback, fake_state, fake_redis_queue,
                                           fake_redis_controller):
    fake_state.get_data.return_value = {"photo_file_id": "photo123", "video_file_id": "video123",
                                        "mode": "many"}
    fake_redis_controller.increase_user_job_count = AsyncMock(return_value=False)

    await swap.confirm_handler(fake_callback, fake_state, fake_redis_queue, fake_redis_controller)

    fake_callback.answer.assert_awaited_once()
    fake_callback.message.delete.assert_awaited_once()
    fake_redis_controller.increase_user_job_count.assert_awaited_once_with(100)
    assert "Превышен лимит добавления задач в очередь:" in fake_callback.message.answer.await_args.args[0]

    fake_redis_controller.is_alive.assert_not_awaited()
    fake_redis_queue.enqueue.assert_not_awaited()
    fake_redis_queue.size.assert_not_awaited()
    fake_redis_controller.decrease_user_job_count.assert_not_awaited()


@pytest.mark.asyncio
async def test_confirm_handler_queue_redis_error(fake_callback, fake_state,
                                                 fake_redis_queue, fake_redis_controller, caplog):
    fake_state.get_data.return_value = {"photo_file_id": "photo123", "video_file_id": "video123",
                                        "mode": "many"}
    fake_redis_queue.enqueue = AsyncMock(side_effect=RedisError("Connection Failed"))

    with caplog.at_level(logging.ERROR):
        await swap.confirm_handler(fake_callback, fake_state, fake_redis_queue, fake_redis_controller)

    fake_callback.answer.assert_awaited_once()
    fake_callback.message.delete.assert_awaited_once()
    fake_redis_controller.increase_user_job_count.assert_awaited_once_with(100)
    fake_redis_controller.is_alive.assert_awaited_once()
    fake_redis_queue.size.assert_awaited_once()

    assert "Не удалось добавить задачу в очередь" in caplog.text
    fake_redis_controller.decrease_user_job_count.assert_awaited_once_with(100)


@pytest.mark.asyncio
async def test_confirm_handler_queue_worker_dead(fake_callback, fake_state,
                                                 fake_redis_queue, fake_redis_controller):
    fake_state.get_data.return_value = {"photo_file_id": "photo123", "video_file_id": "video123",
                                        "mode": "many"}
    fake_redis_controller.is_alive = AsyncMock(return_value=False)

    await swap.confirm_handler(fake_callback, fake_state, fake_redis_queue, fake_redis_controller)

    fake_callback.answer.assert_awaited_once()
    fake_callback.message.delete.assert_awaited_once()
    fake_callback.message.answer.assert_has_awaits([
        call("Задание добавлено в очередь.", reply_markup=build_start_keyboard()),
        call(f"Позиция в очереди ожидания: 1.\n"
             f"Обработчик сейчас оффлайн и приступит к выполнению, "
             f"когда снова запустится.")
    ])
    fake_redis_controller.increase_user_job_count.assert_awaited_once_with(100)
    fake_redis_controller.is_alive.assert_awaited_once()
    fake_redis_queue.size.assert_awaited_once()

    fake_redis_queue.enqueue.assert_awaited_once_with(Job("photo123", "video123", "many", 100, 200))
    fake_redis_controller.decrease_user_job_count.assert_not_awaited()
