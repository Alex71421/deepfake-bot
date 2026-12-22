import asyncio
import logging

from aiogram import Bot, Dispatcher, F
from aiogram.fsm.storage.redis import RedisStorage
from redis.asyncio import Redis

from bot.settings import BOT_TOKEN, ALLOWED_USER_IDS, REDIS_URL
from bot.handlers.common import router as common_router
from bot.handlers.swap import router as swap_router
from shared.redis_controller import RedisController
from shared.redis_queue import RedisQueue


async def main() -> None:
    redis = Redis.from_url(REDIS_URL, decode_responses=True)
    storage = RedisStorage(redis=redis)

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=storage)
    dp.message.filter(F.from_user.id.in_(ALLOWED_USER_IDS))
    dp.callback_query.filter(F.from_user.id.in_(ALLOWED_USER_IDS))
    dp.include_router(common_router)
    dp.include_router(swap_router)

    queue = RedisQueue(redis=redis)
    redis_controller = RedisController(redis=redis)

    try:
        await dp.start_polling(bot, queue=queue, redis_controller=redis_controller)
    finally:
        await redis.aclose()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    logger = logging.getLogger(__name__)

    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("Бот остановлен.")
