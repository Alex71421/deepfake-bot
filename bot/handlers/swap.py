import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery
from redis import RedisError

from bot.keyboards import build_mode_keyboard, build_confirm_keyboard, MODE_LABELS, build_cancel_keyboard, \
    CONFIRM_LABELS, build_start_keyboard
from bot.settings import MAX_VIDEO_DURATION, MAX_VIDEO_SIZE
from bot.states import SwapForm
from shared.redis_controller import RedisController
from shared.redis_queue import RedisQueue
from shared.job import Job
from shared.settings import MAX_JOBS_COUNT_PER_USER

router = Router()
logger = logging.getLogger(__name__)


@router.message(Command("new"))
async def new_handler(message: Message, state: FSMContext, redis_controller: RedisController) -> None:
    """Начинает 1 этап создания дипфейка: ожидает приема фото"""
    await state.clear()

    try:
        if not await redis_controller.user_can_add_job(message.chat.id):
            await message.answer(f"Превышен лимит добавления задач в очередь: {MAX_JOBS_COUNT_PER_USER}\n"
                                 f"Попробуйте добавить задачу после обработки одной из предыдущих",
                                 reply_markup=build_start_keyboard())
            return
    except RedisError as e:
        logger.error("REDIS не смог узнать сколько активных задач у пользователя: %s", e)
        return

    await state.set_state(SwapForm.waiting_face)
    await message.answer("Пришлите фото с лицом", reply_markup=build_cancel_keyboard())


@router.message(F.text == CONFIRM_LABELS["create"])
async def new_text_handler(message: Message, state: FSMContext, redis_controller: RedisController) -> None:
    """Начинает 1 этап создания дипфейка в ответ на текст, вызывает изначальный хендлер"""
    await new_handler(message, state, redis_controller)


@router.message(SwapForm.waiting_face, F.photo)
async def photo_handler(message: Message, state: FSMContext) -> None:
    """Принимает фото и меняет состояние на ожидание видео"""
    photo_file_id = message.photo[-1].file_id
    await state.update_data(photo_file_id=photo_file_id)
    await state.set_state(SwapForm.waiting_video)
    await message.answer("Фото принято, теперь пришлите видео")


@router.message(SwapForm.waiting_face)
async def wrong_photo_handler(message: Message) -> None:
    """Обрабатывает неверный тип файла: пришло не фото"""
    await message.answer("Нужно именно фото", reply_markup=build_cancel_keyboard())


@router.message(SwapForm.waiting_video, F.video)
async def video_handler(message: Message, state: FSMContext) -> None:
    """Принимает видео и меняет состояние на ожидание выбора режима"""
    if message.video.file_size is None or message.video.file_size > MAX_VIDEO_SIZE:
        await message.answer(f"Размер видео превышает допустимое значение {MAX_VIDEO_SIZE // 2 ** 20}мб")
        return
    if message.video.duration is None or message.video.duration > MAX_VIDEO_DURATION:
        await message.answer(f"Длительность видео превышает допустимое значение {MAX_VIDEO_DURATION}с")
        return
    video_file_id = message.video.file_id
    await state.update_data(video_file_id=video_file_id)
    await state.set_state(SwapForm.waiting_mode)
    await message.answer("Видео принято, выберите режим наложения лиц", reply_markup=build_mode_keyboard())


@router.message(SwapForm.waiting_video)
async def wrong_video_handler(message: Message) -> None:
    """Обрабатывает неверный тип файла: пришло не видео"""
    await message.answer("Нужно именно видео", reply_markup=build_cancel_keyboard())


@router.callback_query(SwapForm.waiting_mode, F.data.startswith("mode:"))
async def mode_handler(callback: CallbackQuery, state: FSMContext) -> None:
    """Принимает режим наложения лица по нажатию кнопки выбора"""
    mode = callback.data.split(":")[1]
    await state.update_data(mode=mode)
    await state.set_state(SwapForm.waiting_confirm)
    await callback.message.edit_text(f"Всё готово!\nФото: ✅\nВидео: ✅\nРежим: {MODE_LABELS[mode]}",
                                     reply_markup=build_confirm_keyboard())
    await callback.answer()


@router.message(SwapForm.waiting_mode)
async def wrong_mode_handler(message: Message) -> None:
    """Обрабатывает неверный тип режима наложения: кнопка не нажата"""
    await message.answer("Выберите с помощью кнопки", reply_markup=build_cancel_keyboard())


@router.callback_query(SwapForm.waiting_confirm, F.data.startswith("confirm:"))
async def confirm_handler(callback: CallbackQuery, state: FSMContext, queue: RedisQueue,
                          redis_controller: RedisController) -> None:
    """Получает подтверждение на создание замены лица или отказ"""
    await callback.answer()

    data = await state.get_data()
    if not data:
        return
    await state.clear()

    try:
        await callback.message.delete()
    except TelegramAPIError as e:
        logger.warning("Не удалось удалить сообщение о подтверждении создания ролика : %s", str(e))

    try:
        can_add = await redis_controller.increase_user_job_count(callback.message.chat.id)
    except RedisError as e:
        logger.error("REDIS не смог увеличить счетчик числа задач пользователя : %s", str(e))
        return

    try:
        if not can_add:
            await callback.message.answer(f"Превышен лимит добавления задач в очередь: {MAX_JOBS_COUNT_PER_USER}\n"
                                          f"Попробуйте добавить задачу после обработки одной из предыдущих",
                                          reply_markup=build_start_keyboard())
            return
    except TelegramAPIError as e:
        logger.error("Не удалось отправить сообщение о превышении лимита постановки задач : %s", str(e))
        return

    enqueued = False
    try:
        # queue.size() + 1 - чтобы избежать гонки сообщений, queue.enqueue(job) вызывается после изменения сообщения
        try:
            await callback.message.answer("Задание добавлено в очередь.", reply_markup=build_start_keyboard())
        except TelegramAPIError as e:
            logger.error("Не удалось отправить сообщение о постановке в очередь : %s", str(e))
            return

        try:
            position = await queue.size() + 1
            if await redis_controller.is_alive():
                new_message = await callback.message.answer(f"Позиция в очереди ожидания: {position}")
            else:
                new_message = await callback.message.answer(f"Позиция в очереди ожидания: {position}.\n"
                                                            f"Обработчик сейчас оффлайн и приступит к выполнению, "
                                                            f"когда снова запустится.")
        except (TelegramAPIError, RedisError) as e:
            logger.warning("Не удалось отправить сообщение о позиции в очереди : %s", str(e))
            new_message = None

        if new_message is not None:
            job_message = new_message.message_id
        else:
            job_message = None

        job = Job(data["photo_file_id"], data["video_file_id"], data["mode"],
                  callback.message.chat.id, job_message)

        try:
            await queue.enqueue(job)
            enqueued = True
        except RedisError as e:
            logger.error("Не удалось добавить задачу в очередь : %s", str(e))
    finally:
        try:
            if enqueued is False:
                await redis_controller.decrease_user_job_count(callback.message.chat.id)
        except RedisError as e:
            logger.error("REDIS не смог уменьшить счетчик числа задач пользователя : %s", str(e))


@router.message(SwapForm.waiting_confirm)
async def wrong_confirm_handler(message: Message) -> None:
    """Обрабатывает неверный тип подтверждения: кнопка не нажата"""
    await message.answer("Выберите с помощью кнопки", reply_markup=build_cancel_keyboard())
