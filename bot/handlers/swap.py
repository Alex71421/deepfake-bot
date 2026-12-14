import asyncio
import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery

from bot.jobs import Job
from bot.keyboards import build_mode_keyboard, build_confirm_keyboard, MODE_LABELS, build_cancel_keyboard, \
    CONFIRM_LABELS, build_start_keyboard
from bot.settings import MAX_VIDEO_DURATION, MAX_VIDEO_SIZE
from bot.states import SwapForm

router = Router()
logger = logging.getLogger(__name__)


@router.message(Command("new"))
async def new_handler(message: Message, state: FSMContext) -> None:
    """Начинает 1 этап создания дипфейка: ожидает приема фото"""
    await state.clear()
    await state.set_state(SwapForm.waiting_face)
    await message.answer("Пришлите фото с лицом", reply_markup=build_cancel_keyboard())


@router.message(F.text == CONFIRM_LABELS["create"])
async def new_text_handler(message: Message, state: FSMContext) -> None:
    """Начинает 1 этап создания дипфейка в ответ на текст, вызывает изначальный хендлер"""
    await new_handler(message, state)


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
async def confirm_handler(callback: CallbackQuery, state: FSMContext, queue: asyncio.Queue) -> None:
    """Получает подтверждение на создание замены лица или отказ"""
    await callback.answer()

    # queue.qsize() + 1 - чтобы избежать гонки сообщений, queue.put(job) вызывается после изменения сообщения
    try:
        await callback.message.answer("Задание добавлено в очередь.",  reply_markup=build_start_keyboard())
    except TelegramAPIError as e:
        logger.error("Не удалось отправить сообщение о постановке в очередь : %s", str(e))
        return

    try:
        new_message = await callback.message.answer(f"Позиция в очереди ожидания: {queue.qsize() + 1}")
    except TelegramAPIError as e:
        logger.warning("Не удалось отправить сообщение о позиции в очереди : %s", str(e))
        new_message = None

    try:
        await callback.message.delete()
    except TelegramAPIError as e:
        logger.warning("Не удалось удалить сообщение о подтверждении создания ролика : %s", str(e))

    data = await state.get_data()
    await state.clear()

    if new_message is not None:
        job_message = new_message.message_id
    else:
        job_message = None

    job = Job(data["photo_file_id"], data["video_file_id"], data["mode"],
              callback.message.chat.id, job_message)

    await queue.put(job)


@router.message(SwapForm.waiting_confirm)
async def wrong_confirm_handler(message: Message) -> None:
    """Обрабатывает неверный тип подтверждения: кнопка не нажата"""
    await message.answer("Выберите с помощью кнопки", reply_markup=build_cancel_keyboard())
