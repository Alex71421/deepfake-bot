from unittest.mock import MagicMock, AsyncMock

import pytest

from shared.redis_controller import RedisController
from shared.settings import REDIS_WORKER_ALIVE_KEY, REDIS_USER_JOBS_COUNT_KEY, MAX_JOBS_COUNT_PER_USER


@pytest.fixture
def fake_redis() -> MagicMock:
    redis = MagicMock()
    return redis


@pytest.mark.asyncio
async def test_redis_controller_alive(fake_redis: MagicMock):
    redis_controller = RedisController(fake_redis)
    fake_redis.exists = AsyncMock(return_value=1)

    result = await redis_controller.is_alive()

    fake_redis.exists.assert_awaited_once_with(REDIS_WORKER_ALIVE_KEY)
    assert result is True


@pytest.mark.asyncio
async def test_redis_controller_dead(fake_redis: MagicMock):
    redis_controller = RedisController(fake_redis)
    fake_redis.exists = AsyncMock(return_value=0)

    result = await redis_controller.is_alive()

    fake_redis.exists.assert_awaited_once_with(REDIS_WORKER_ALIVE_KEY)
    assert result is False


@pytest.mark.parametrize(
    "user_job_count, expected_result",
    [
        ("1", 1),
        (None, 0)
    ]
)
@pytest.mark.asyncio
async def test_redis_controller_user_job_count(fake_redis: MagicMock, user_job_count, expected_result):
    redis_controller = RedisController(fake_redis)
    fake_redis.get = AsyncMock(return_value=user_job_count)

    result = await redis_controller.get_user_job_count(100)

    fake_redis.get.assert_awaited_once_with(f"{REDIS_USER_JOBS_COUNT_KEY}:{100}")
    assert result == expected_result


@pytest.mark.parametrize(
    "user_job_count, expected_result",
    [
        ("0", True),
        (str(MAX_JOBS_COUNT_PER_USER - 1), True),
        (str(MAX_JOBS_COUNT_PER_USER), False),
    ]
)
@pytest.mark.asyncio
async def test_user_can_add_job(fake_redis: MagicMock, user_job_count, expected_result):
    redis_controller = RedisController(fake_redis)
    fake_redis.get = AsyncMock(return_value=user_job_count)

    result = await redis_controller.user_can_add_job(100)

    fake_redis.get.assert_awaited_once_with(f"{REDIS_USER_JOBS_COUNT_KEY}:{100}")
    assert result == expected_result


@pytest.mark.asyncio
async def test_increase_user_job_count_success(fake_redis: MagicMock):
    redis_controller = RedisController(fake_redis)
    fake_redis.incr = AsyncMock(return_value=MAX_JOBS_COUNT_PER_USER)
    fake_redis.decr = AsyncMock()

    result = await redis_controller.increase_user_job_count(100)

    fake_redis.incr.assert_awaited_once_with(f"{REDIS_USER_JOBS_COUNT_KEY}:{100}")
    assert result is True
    fake_redis.decr.assert_not_awaited()


@pytest.mark.asyncio
async def test_increase_user_job_count_fail(fake_redis: MagicMock):
    redis_controller = RedisController(fake_redis)
    fake_redis.incr = AsyncMock(return_value=MAX_JOBS_COUNT_PER_USER + 1)
    fake_redis.decr = AsyncMock()

    result = await redis_controller.increase_user_job_count(100)

    fake_redis.incr.assert_awaited_once_with(f"{REDIS_USER_JOBS_COUNT_KEY}:{100}")
    assert result is False
    fake_redis.decr.assert_awaited_once_with(f"{REDIS_USER_JOBS_COUNT_KEY}:{100}")


@pytest.mark.asyncio
async def test_decrease_user_job_count_success(fake_redis: MagicMock):
    redis_controller = RedisController(fake_redis)
    fake_redis.decr = AsyncMock(return_value=MAX_JOBS_COUNT_PER_USER - 1)
    fake_redis.incr = AsyncMock()

    result = await redis_controller.decrease_user_job_count(100)

    fake_redis.decr.assert_awaited_once_with(f"{REDIS_USER_JOBS_COUNT_KEY}:{100}")
    assert result is True
    fake_redis.incr.assert_not_awaited()


@pytest.mark.asyncio
async def test_decrease_user_job_count_fail(fake_redis: MagicMock):
    redis_controller = RedisController(fake_redis)
    fake_redis.decr = AsyncMock(return_value=-1)
    fake_redis.incr = AsyncMock()

    result = await redis_controller.decrease_user_job_count(100)

    fake_redis.decr.assert_awaited_once_with(f"{REDIS_USER_JOBS_COUNT_KEY}:{100}")
    assert result is False
    fake_redis.incr.assert_awaited_once_with(f"{REDIS_USER_JOBS_COUNT_KEY}:{100}")