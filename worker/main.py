import asyncio
import logging

from aiogram import Bot
from redis.asyncio import Redis

from shared.redis_controller import RedisController
from shared.redis_queue import RedisQueue
from worker.heartbeat import heartbeat
from worker.jobs import clean_jobs_dir
from worker.settings import REDIS_URL, BOT_TOKEN
from worker.queue_manager import process_queue


async def main() -> None:
    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    queue = RedisQueue(redis)
    redis_controller = RedisController(redis)
    bot = Bot(token=BOT_TOKEN)

    heartbeat_task = asyncio.create_task(heartbeat(redis))

    try:
        await process_queue(bot, queue, redis_controller)
    finally:
        await bot.session.close()
        heartbeat_task.cancel()
        try:
            await heartbeat_task
        except asyncio.CancelledError:
            pass
        await redis.aclose()



if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger(__name__)
    clean_jobs_dir()
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Воркер остановлен.")
