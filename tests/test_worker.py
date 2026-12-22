import asyncio
import logging
import re
from asyncio import CancelledError
from pathlib import Path
from unittest.mock import MagicMock, AsyncMock, call

import pytest
from redis import RedisError

from shared.settings import REDIS_WORKER_ALIVE_KEY
from worker import swap
from worker.heartbeat import heartbeat
from worker.settings import REDIS_HEARTBEAT_DEATH_INTERVAL, REDIS_HEARTBEAT_UPDATE_INTERVAL
from worker.swap import parse_progress, get_output_name, run_facefusion


@pytest.fixture
def fake_redis() -> MagicMock:
    redis = MagicMock()
    redis.set = AsyncMock()
    redis.delete = AsyncMock()
    return redis


@pytest.mark.parametrize(
    "output, expected",
    [
        ("processing: 0%", ("processing", 0)),
        ("processing: 45%", ("processing", 45)),
        ("FaceFusion started", None),
    ]
)
def test_parse_progress(output, expected):
    result = parse_progress(output)
    assert result == expected


def test_get_output_name_empty(tmp_path):
    assert tmp_path / "result_1.mp4" == get_output_name(tmp_path)


def test_get_output_name_first_exists(tmp_path):
    (tmp_path / "result_1.mp4").touch()
    assert tmp_path / "result_2.mp4" == get_output_name(tmp_path)


def test_get_output_name_second_exists(tmp_path):
    (tmp_path / "result_1.mp4").touch()
    (tmp_path / "result_2.mp4").touch()
    assert tmp_path / "result_3.mp4" == get_output_name(tmp_path)


@pytest.mark.asyncio
async def test_run_facefusion_missing_source(tmp_path):
    source = tmp_path / "photo.jpg"
    target = tmp_path / "video.mp4"
    output = tmp_path / "result.mp4"
    with pytest.raises(FileNotFoundError, match=re.escape(f"файл не найден: {source}")):
        await run_facefusion(source, target, output)


@pytest.mark.asyncio
async def test_run_facefusion_missing_target(tmp_path):
    source = tmp_path / "photo.jpg"
    target = tmp_path / "video.mp4"
    output = tmp_path / "result.mp4"
    source.touch()
    with pytest.raises(FileNotFoundError, match=re.escape(f"файл не найден: {target}")):
        await run_facefusion(source, target, output)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stdout, expected",
    [
        (b"30000/1001\n", 30),
        (b"60/1\n", 60),
        (b"600/1\n", 60),
        (b"5/1\n", 15),
        (b"0/0\n", 30)
    ]
)
async def test_get_video_fps_parsing(stdout, expected, monkeypatch):
    fake_process = MagicMock(returncode=0)
    fake_process.communicate = AsyncMock(return_value=(stdout, b""))
    monkeypatch.setattr(asyncio,"create_subprocess_exec", AsyncMock(return_value=fake_process))
    assert await swap.get_video_fps(Path("video.mp4")) == expected


@pytest.mark.asyncio
async def test_get_video_fps_ffprobe_error(monkeypatch):
    fake_process = MagicMock(returncode=1)
    fake_process.communicate = AsyncMock(return_value=(b"", b"Error"))
    monkeypatch.setattr(asyncio,"create_subprocess_exec", AsyncMock(return_value=fake_process))
    assert await swap.get_video_fps(Path("video.mp4")) == 30


@pytest.mark.asyncio
async def test_normalize_video_fps_error(tmp_path, monkeypatch):
    monkeypatch.setattr(swap, "get_video_fps", AsyncMock(return_value=30))
    fake_process = MagicMock(returncode=1)
    fake_process.communicate = AsyncMock(return_value=(b"", b"Bad Video"))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=fake_process))

    output = tmp_path / "output.mp4"
    output.touch()

    with pytest.raises(RuntimeError, match="Bad Video"):
        await swap.normalize_video_fps(Path("input.mp4"), output)


@pytest.mark.asyncio
async def test_normalize_video_fps_empty_output(tmp_path, monkeypatch):
    monkeypatch.setattr(swap, "get_video_fps", AsyncMock(return_value=30))
    fake_process = MagicMock(returncode=0)
    fake_process.communicate = AsyncMock(return_value=(b"", b""))
    monkeypatch.setattr(asyncio, "create_subprocess_exec", AsyncMock(return_value=fake_process))

    output = tmp_path / "output.mp4"
    output.touch()

    with pytest.raises(RuntimeError, match="файл пуст или не существует"):
        await swap.normalize_video_fps(Path("input.mp4"), output)


@pytest.mark.asyncio
async def test_normalize_video_fps_success(tmp_path, monkeypatch):
    monkeypatch.setattr(swap, "get_video_fps", AsyncMock(return_value=60))
    fake_process = MagicMock(returncode=0)
    fake_process.communicate = AsyncMock(return_value=(b"", b""))
    mock_exec = AsyncMock(return_value=fake_process)
    monkeypatch.setattr(asyncio, "create_subprocess_exec", mock_exec)

    output = tmp_path / "output.mp4"
    output.write_bytes(b"video")

    await swap.normalize_video_fps(Path("input.mp4"), output)
    assert "fps=60" in mock_exec.call_args.args


@pytest.mark.asyncio
async def test_heartbeat_normal(fake_redis, monkeypatch):
    fake_asyncio_sleep = AsyncMock(side_effect=[None, CancelledError()])
    monkeypatch.setattr(asyncio, "sleep", fake_asyncio_sleep)

    with pytest.raises(CancelledError):
        await heartbeat(fake_redis)

    fake_redis.set.assert_has_awaits([
        call(REDIS_WORKER_ALIVE_KEY, 1, ex=REDIS_HEARTBEAT_DEATH_INTERVAL),
        call(REDIS_WORKER_ALIVE_KEY, 1, ex=REDIS_HEARTBEAT_DEATH_INTERVAL),
        ])

    fake_asyncio_sleep.assert_has_awaits([
        call(REDIS_HEARTBEAT_UPDATE_INTERVAL),
        call(REDIS_HEARTBEAT_UPDATE_INTERVAL),
    ])

    fake_redis.delete.assert_awaited_once_with(REDIS_WORKER_ALIVE_KEY)


@pytest.mark.asyncio
async def test_heartbeat_redis_set_error(fake_redis, monkeypatch, caplog):
    fake_asyncio_sleep = AsyncMock(side_effect=[None, CancelledError()])
    monkeypatch.setattr(asyncio, "sleep", fake_asyncio_sleep)
    fake_redis.set = AsyncMock(side_effect=RedisError())

    with pytest.raises(CancelledError), caplog.at_level(logging.WARNING):
        await heartbeat(fake_redis)

    fake_redis.set.assert_has_awaits([
        call(REDIS_WORKER_ALIVE_KEY, 1, ex=REDIS_HEARTBEAT_DEATH_INTERVAL),
        call(REDIS_WORKER_ALIVE_KEY, 1, ex=REDIS_HEARTBEAT_DEATH_INTERVAL),
    ])

    fake_asyncio_sleep.assert_has_awaits([
        call(REDIS_HEARTBEAT_UPDATE_INTERVAL),
        call(REDIS_HEARTBEAT_UPDATE_INTERVAL),
    ])

    assert "Не удалось отправить пульс:" in caplog.text
    fake_redis.delete.assert_awaited_once_with(REDIS_WORKER_ALIVE_KEY)


@pytest.mark.asyncio
async def test_heartbeat_redis_delete_error(fake_redis, monkeypatch, caplog):
    fake_asyncio_sleep = AsyncMock(side_effect=[None, CancelledError()])
    monkeypatch.setattr(asyncio, "sleep", fake_asyncio_sleep)
    fake_redis.delete = AsyncMock(side_effect=RedisError())

    with pytest.raises(CancelledError), caplog.at_level(logging.WARNING):
        await heartbeat(fake_redis)

    fake_redis.set.assert_has_awaits([
        call(REDIS_WORKER_ALIVE_KEY, 1, ex=REDIS_HEARTBEAT_DEATH_INTERVAL),
        call(REDIS_WORKER_ALIVE_KEY, 1, ex=REDIS_HEARTBEAT_DEATH_INTERVAL),
    ])

    fake_asyncio_sleep.assert_has_awaits([
        call(REDIS_HEARTBEAT_UPDATE_INTERVAL),
        call(REDIS_HEARTBEAT_UPDATE_INTERVAL),
    ])

    assert f"REDIS не удалось удалить ключ {REDIS_WORKER_ALIVE_KEY}:" in caplog.text
    fake_redis.delete.assert_awaited_once_with(REDIS_WORKER_ALIVE_KEY)