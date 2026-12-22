from unittest.mock import MagicMock, AsyncMock

import pytest

from shared.job import Job
from shared.redis_queue import RedisQueue
from shared.settings import REDIS_BRPOP_TIMEOUT


@pytest.fixture
def fake_redis() -> MagicMock:
    redis = MagicMock()
    redis.lpush = AsyncMock(return_value=1)
    redis.llen = AsyncMock(return_value=1)
    return redis


@pytest.fixture
def sample_job() -> Job:
    return Job("photo_id", "video_id", "mode", 100, 200)


@pytest.mark.asyncio
async def test_redis_queue_enqueue(fake_redis: MagicMock, sample_job: Job) -> None:
    queue = RedisQueue(redis=fake_redis)
    result = await queue.enqueue(sample_job)

    fake_redis.lpush.assert_awaited_once_with("jobs", sample_job.to_json())
    assert result == 1


@pytest.mark.asyncio
async def test_redis_queue_dequeue_success(fake_redis: MagicMock, sample_job: Job) -> None:
    queue = RedisQueue(redis=fake_redis)
    fake_redis.brpop = AsyncMock(return_value=("jobs", sample_job.to_json()))

    result = await queue.dequeue()

    fake_redis.brpop.assert_awaited_once_with("jobs", timeout=REDIS_BRPOP_TIMEOUT)
    assert result == sample_job


@pytest.mark.asyncio
async def test_redis_queue_dequeue_empty(fake_redis: MagicMock) -> None:
    queue = RedisQueue(redis=fake_redis)
    fake_redis.brpop = AsyncMock(return_value=None)

    result = await queue.dequeue()

    fake_redis.brpop.assert_awaited_once()
    assert result is None


@pytest.mark.asyncio
async def test_redis_queue_size(fake_redis: MagicMock) -> None:
    queue = RedisQueue(redis=fake_redis)

    result = await queue.size()

    fake_redis.llen.assert_awaited_once_with("jobs")
    assert result == 1