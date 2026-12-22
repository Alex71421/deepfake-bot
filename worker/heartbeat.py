import asyncio
import logging

from redis import RedisError
from redis.asyncio import Redis

from shared.settings import REDIS_WORKER_ALIVE_KEY
from worker.settings import REDIS_HEARTBEAT_DEATH_INTERVAL, REDIS_HEARTBEAT_UPDATE_INTERVAL

logger = logging.getLogger(__name__)


async def heartbeat(redis: Redis) -> None:
    """Отвечает за отправку пульса в REDIS"""
    try:
        while True:
            try:
                await redis.set(REDIS_WORKER_ALIVE_KEY, 1, ex=REDIS_HEARTBEAT_DEATH_INTERVAL)
            except RedisError as e:
                logger.warning("Не удалось отправить пульс: %s", e)
            await asyncio.sleep(REDIS_HEARTBEAT_UPDATE_INTERVAL)
    finally:
        try:
            await redis.delete(REDIS_WORKER_ALIVE_KEY)
        except RedisError as e:
            logger.warning("REDIS не удалось удалить ключ %s: %s", REDIS_WORKER_ALIVE_KEY, e)
