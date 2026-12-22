from redis.asyncio import Redis

from shared.job import Job
from shared.settings import REDIS_BRPOP_TIMEOUT


class RedisQueue:
    """Очередь хранящая задачи в Redis"""
    def __init__(self, redis: Redis, queue_name: str = "jobs") -> None:
        self.redis = redis
        self.queue_name = queue_name

    async def enqueue(self, job: Job) -> int:
        """Добавляет Job в очередь"""
        return await self.redis.lpush(self.queue_name, job.to_json())

    async def dequeue(self) -> Job | None:
        """Возвращает текущую Job и убирает ее из очереди"""
        result = await self.redis.brpop(self.queue_name, timeout=REDIS_BRPOP_TIMEOUT)
        if not result:
            return None
        # В result[0] лежит ключ в result[1] - значение
        return Job.from_json(result[1])

    async def size(self) -> int:
        """Возвращает размер очереди"""
        return await self.redis.llen(self.queue_name)
