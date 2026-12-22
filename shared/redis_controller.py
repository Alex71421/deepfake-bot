from redis import Redis

from shared.settings import REDIS_WORKER_ALIVE_KEY, MAX_JOBS_COUNT_PER_USER, REDIS_USER_JOBS_COUNT_KEY


class RedisController:
    """Обработчик команд в Redis"""

    def __init__(self, redis: Redis):
        self.redis = redis

    async def is_alive(self) -> bool:
        """Возвращает жив ли воркер или нет"""
        return await self.redis.exists(REDIS_WORKER_ALIVE_KEY) == 1

    async def get_user_job_count(self, chat_id: int) -> int:
        """Возвращает количество задач у текущего пользователя"""
        user_job_count = await self.redis.get(f"{REDIS_USER_JOBS_COUNT_KEY}:{chat_id}")
        if user_job_count is None:
            return 0
        return int(user_job_count)

    async def user_can_add_job(self, chat_id: int) -> bool:
        """Возвращает True, если пользователь может добавить задачу в очередь"""
        if await self.get_user_job_count(chat_id) + 1 <= MAX_JOBS_COUNT_PER_USER:
            return True
        return False

    async def increase_user_job_count(self, chat_id: int) -> bool:
        """Увеличивает счетчик числа задач пользователя в очереди на 1.
        Если превышен лимит - возврат False, иначе True"""
        job_number = await self.redis.incr(f"{REDIS_USER_JOBS_COUNT_KEY}:{chat_id}")
        if job_number <= MAX_JOBS_COUNT_PER_USER:
            return True
        await self.redis.decr(f"{REDIS_USER_JOBS_COUNT_KEY}:{chat_id}")
        return False

    async def decrease_user_job_count(self, chat_id: int) -> bool:
        """Уменьшает счетчик числа задач пользователя в очереди на 1.
        Если задач стало меньше 0 - возврат False, иначе True"""
        job_number = await self.redis.decr(f"{REDIS_USER_JOBS_COUNT_KEY}:{chat_id}")
        if job_number >= 0:
            return True
        await self.redis.incr(f"{REDIS_USER_JOBS_COUNT_KEY}:{chat_id}")
        return False
