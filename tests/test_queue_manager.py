import logging
from asyncio import CancelledError
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock

import pytest
from aiogram.exceptions import TelegramNetworkError
from redis import RedisError

from shared.job import Job
from worker import queue_manager


@pytest.fixture
def job_dir(tmp_path, monkeypatch) -> Path:
    """Создает временную папку и подменяет create_job_dir"""
    path = tmp_path / "job"
    path.mkdir()
    monkeypatch.setattr(queue_manager, "create_job_dir", lambda: path)
    return path


@pytest.fixture
def fake_bot() -> MagicMock:
    bot = MagicMock()
    bot.send_message = AsyncMock(return_value=MagicMock(message_id=2))
    bot.send_video = AsyncMock()
    return bot


@pytest.fixture
def sample_job() -> Job:
    return Job("photo_id", "video_id", "mode", 77, 1)


@pytest.fixture
def fake_redis_controller() -> MagicMock:
    redis_controller = MagicMock()
    redis_controller.decrease_user_job_count = AsyncMock(return_value=True)
    return redis_controller


@pytest.fixture
def fake_redis_queue(sample_job) -> MagicMock:
    redis_queue = MagicMock()
    redis_queue.dequeue = AsyncMock(side_effect=[sample_job, None, CancelledError()])
    return redis_queue


async def fake_run_facefusion(source, target, output, **kwargs):
    output.write_bytes(b"fake_video")


@pytest.mark.asyncio
async def test_process_job_download_error(job_dir, fake_bot, sample_job, monkeypatch):
    monkeypatch.setattr(queue_manager, "download_inputs", AsyncMock(side_effect=TimeoutError("timeout")))

    mock_run_facefusion = AsyncMock()
    monkeypatch.setattr(queue_manager, "run_facefusion", mock_run_facefusion)

    mock_update_message_text = AsyncMock()
    monkeypatch.setattr(queue_manager, "update_message_text", mock_update_message_text)

    await queue_manager.process_job(fake_bot, sample_job)

    mock_update_message_text.assert_awaited_with(fake_bot, sample_job.chat_id, 1,
                                                 "Не удалось скачать файлы. Попробуй ещё раз")
    mock_run_facefusion.assert_not_awaited()
    fake_bot.send_video.assert_not_awaited()
    assert not job_dir.exists()


@pytest.mark.asyncio
async def test_process_job_facefusion_error(job_dir, fake_bot, sample_job, monkeypatch):
    mock_download_files = AsyncMock(return_value=(job_dir / "source.jpg", job_dir / "target.mp4"))
    monkeypatch.setattr(queue_manager, "download_inputs", mock_download_files)

    mock_update_message_text = AsyncMock()
    monkeypatch.setattr(queue_manager, "update_message_text", mock_update_message_text)

    mock_run_facefusion = AsyncMock(side_effect=RuntimeError("error"))
    monkeypatch.setattr(queue_manager, "run_facefusion", mock_run_facefusion)

    await queue_manager.process_job(fake_bot, sample_job)

    mock_update_message_text.assert_awaited_with(fake_bot, 77, 1, "Не удалось обработать видео. Попробуй ещё раз")
    fake_bot.send_video.assert_not_awaited()
    assert not job_dir.exists()


@pytest.mark.asyncio
async def test_process_job_success(job_dir, fake_bot, sample_job, monkeypatch):
    mock_download_files = AsyncMock(return_value=(job_dir / "source.jpg", job_dir / "target.mp4"))
    monkeypatch.setattr(queue_manager, "download_inputs", mock_download_files)

    mock_update_message_text = AsyncMock()
    monkeypatch.setattr(queue_manager, "update_message_text", mock_update_message_text)

    mock_run_facefusion = AsyncMock(side_effect=fake_run_facefusion)
    monkeypatch.setattr(queue_manager, "run_facefusion", mock_run_facefusion)

    await queue_manager.process_job(fake_bot, sample_job)

    fake_bot.send_video.assert_awaited_once()
    mock_update_message_text.assert_awaited_with(fake_bot, 77, 1, "Готово!")
    fake_bot.send_message.assert_not_awaited()
    assert not job_dir.exists()


@pytest.mark.asyncio
async def test_process_job_bot_send_fail(job_dir, fake_bot, sample_job, monkeypatch):
    mock_download_inputs = AsyncMock(return_value=(job_dir / "source.jpg", job_dir / "target.mp4"))
    monkeypatch.setattr(queue_manager, "download_inputs", mock_download_inputs)

    mock_run_facefusion = AsyncMock(side_effect=fake_run_facefusion)
    monkeypatch.setattr(queue_manager, "run_facefusion", mock_run_facefusion)

    mock_update_message_text = AsyncMock()
    monkeypatch.setattr(queue_manager, "update_message_text", mock_update_message_text)
    fake_bot.send_video.side_effect = TelegramNetworkError(method=MagicMock(), message="Timeout")

    await queue_manager.process_job(fake_bot, sample_job)

    mock_update_message_text.assert_awaited_with(fake_bot, 77, 1, "Отправка не подтверждена. Видео еще может прийти")
    assert not job_dir.exists()


@pytest.mark.asyncio
async def test_process_job_without_message_id(job_dir, fake_bot, sample_job, monkeypatch):
    mock_download_inputs = AsyncMock(return_value=(job_dir / "source.jpg", job_dir / "target.mp4"))
    monkeypatch.setattr(queue_manager, "download_inputs", mock_download_inputs)

    mock_run_facefusion = AsyncMock(side_effect=fake_run_facefusion)
    monkeypatch.setattr(queue_manager, "run_facefusion", mock_run_facefusion)

    mock_update_message_text = AsyncMock()
    monkeypatch.setattr(queue_manager, "update_message_text", mock_update_message_text)

    sample_job.message_id = None

    await queue_manager.process_job(fake_bot, sample_job)

    fake_bot.send_message.assert_awaited_once_with(77, "Скачиваю файлы...")
    mock_update_message_text.assert_awaited_with(fake_bot, 77, 2, "Готово!")


@pytest.mark.asyncio
async def test_process_queue_normal(fake_bot, monkeypatch, sample_job,
                                    fake_redis_controller, fake_redis_queue):
    fake_process_job = AsyncMock()
    monkeypatch.setattr(queue_manager, "process_job", fake_process_job)

    with pytest.raises(CancelledError):
        await queue_manager.process_queue(fake_bot, fake_redis_queue, fake_redis_controller)

    assert fake_redis_queue.dequeue.await_count == 3
    fake_process_job.assert_awaited_once_with(fake_bot, sample_job)
    fake_redis_controller.decrease_user_job_count.assert_awaited_once_with(77)


@pytest.mark.asyncio
async def test_process_queue_unexpected_error(fake_bot, monkeypatch, sample_job,
                                              fake_redis_controller, fake_redis_queue, caplog):
    fake_process_job = AsyncMock(side_effect=[RuntimeError()])
    monkeypatch.setattr(queue_manager, "process_job", fake_process_job)

    with caplog.at_level(logging.ERROR), pytest.raises(CancelledError):
        await queue_manager.process_queue(fake_bot, fake_redis_queue, fake_redis_controller)

    assert "Непредвиденная ошибка при обработке задания" in caplog.text
    assert fake_redis_queue.dequeue.await_count == 3
    fake_process_job.assert_awaited_once_with(fake_bot, sample_job)
    fake_redis_controller.decrease_user_job_count.assert_awaited_once_with(77)


@pytest.mark.asyncio
async def test_process_queue_redis_error(fake_bot, monkeypatch, sample_job,
                                         fake_redis_controller, fake_redis_queue, caplog):
    fake_process_job = AsyncMock()
    monkeypatch.setattr(queue_manager, "process_job", fake_process_job)
    fake_redis_controller.decrease_user_job_count = AsyncMock(side_effect=[RedisError()])

    with caplog.at_level(logging.ERROR), pytest.raises(CancelledError):
        await queue_manager.process_queue(fake_bot, fake_redis_queue, fake_redis_controller)

    assert "REDIS не смог уменьшить счетчик числа задач пользователя" in caplog.text
    assert fake_redis_queue.dequeue.await_count == 3
    fake_process_job.assert_awaited_once_with(fake_bot, sample_job)
    fake_redis_controller.decrease_user_job_count.assert_awaited_once_with(77)
