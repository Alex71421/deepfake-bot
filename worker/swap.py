import argparse
import asyncio
import logging
import os
import re
from collections import deque
from pathlib import Path
from collections.abc import Callable, Awaitable
from fractions import Fraction

from worker.settings import FACEFUSION_PYTHON, FACEFUSION_DIRECTORY, FACEFUSION_TIMEOUT, FACEFUSION_ENV_DIR, OUTPUT_DIR, \
    INPUT_DIR, FFMPEG_PATH, FFPROBE_PATH

logger = logging.getLogger(__name__)


async def run_facefusion(source: Path, target: Path, output: Path, face_selector_mode: str = "many",
                         on_progress: Callable[[str, int], Awaitable[None]] | None = None) -> None:
    """Заменяет лицо в видео с помощью FaceFusion.

    Args:
        source: путь к фото с лицом для замены
        target: путь к обрабатываемому видео
        output: путь куда будет сохранен результат
        face_selector_mode: режим сколько лиц будет заменено на видео
        on_progress: функция для вывода прогресса обработки

    Raises:
        FileNotFoundError: Если source или target не существуют
        RuntimeError: Если FaceFusion завершился с ошибкой или превысил допустимое время
    """
    if not source.is_file():
        raise FileNotFoundError(f"файл не найден: {source}")
    if not target.is_file():
        raise FileNotFoundError(f"файл не найден: {target}")

    output.parent.mkdir(parents=True, exist_ok=True)

    normalized_target = output.parent / f"{target.stem}_cfr.mp4"

    try:
        await normalize_video_fps(target, normalized_target)

        command = [
            str(FACEFUSION_PYTHON),
            str(FACEFUSION_DIRECTORY / "facefusion.py"),
            "headless-run",
            "-s", str(source),
            "-t", str(normalized_target),
            "-o", str(output),
            "--processors", "face_swapper", "face_enhancer",
            "--face-detector-model", "retinaface",
            "--face-detector-angles", "0",
            "--face-detector-score", "0.35",
            "--execution-providers", "cuda",
            "--execution-thread-count", "4",
            "--face-selector-mode", face_selector_mode,
            "--reference-face-distance", "0.5",
            "--output-video-quality", "55",
            "--output-video-preset", "medium",
            "--output-audio-encoder", "aac",
            "--face-mask-types", "box", "occlusion",
            "--face-mask-blur", "0.3",
            "--face-landmarker-model", "2dfan4",
            "--face-occluder-model", "xseg_1",
            "--face-enhancer-model", "gfpgan_1.4",
            "--face-enhancer-blend", "50",
            "--face-swapper-pixel-boost", "256x256",
            "--face-swapper-model", "inswapper_128_fp16",
            "--video-memory-strategy", "strict",
            "--face-swapper-weight", "1.0",
        ]

        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=FACEFUSION_DIRECTORY,
            env=build_facefusion_env(),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )

        try:
            output_tail = await asyncio.wait_for(read_output(process.stdout, on_progress), timeout=FACEFUSION_TIMEOUT)
        except TimeoutError:
            process.kill()
            raise RuntimeError(f"FaceFusion не уложился в {FACEFUSION_TIMEOUT // 60} минут") from None
        except asyncio.CancelledError:
            process.kill()
            raise
        finally:
            await process.wait()

        if process.returncode != 0:
            raise RuntimeError(f"FaceFusion завершился с кодом {process.returncode}: {output_tail}")
        elif not output.is_file() or output.stat().st_size == 0:
            raise RuntimeError(f"FaceFusion завершился успешно, но файл не создан или пуст : {output_tail}")
    finally:
        normalized_target.unlink(missing_ok=True)


def get_output_name(folder: Path) -> Path:
    """Возвращает свободное имя файла в формате путь.../result_x.mp4"""
    file_number = 1
    while True:
        candidate = folder / f"result_{file_number}.mp4"
        if not candidate.exists():
            return candidate
        file_number += 1


def build_facefusion_env() -> dict[str, str]:
    """Возвращает копию окружения с путями FaceFusion"""
    env = os.environ.copy()
    facefusion_paths = os.pathsep.join([
        str(FACEFUSION_ENV_DIR),
        str(FACEFUSION_ENV_DIR / "Library" / "bin"),
        str(FACEFUSION_ENV_DIR / "Scripts"),
    ])

    env["PATH"] = facefusion_paths + os.pathsep + env["PATH"]
    return env


async def read_output(stream: asyncio.StreamReader,
                      on_progress: Callable[[str, int], Awaitable[None]] | None = None) -> str:
    """Выводит данные потока и возвращает последние 20 строк"""
    buffer = ""
    last_progress = None
    tail = deque(maxlen=20)
    while True:
        chunk = await stream.read(1024)
        if not chunk:
            break
        buffer += chunk.decode(errors="replace")
        parts = re.split(r"[\r\n]", buffer)
        buffer = parts.pop()

        for part in parts:
            part_data = parse_progress(part)
            if part_data:
                if last_progress != part_data:
                    if on_progress is not None:
                        await on_progress(part_data[0], part_data[1])
                    last_progress = part_data
            elif part:
                tail.append(part)
                logger.debug(part)
    if buffer:
        part_data = parse_progress(buffer)
        if part_data:
            if on_progress is not None:
                await on_progress(part_data[0], part_data[1])
        else:
            tail.append(buffer)
            logger.debug(buffer)

    return "\n".join(tail)


def parse_progress(line: str) -> tuple[str, int] | None:
    """Парсит строку из потока facefusion и возвращает название процесса и %выполнения"""
    match = re.search(r"(\w+):\s+(\d+)%", line)
    if match:
        return match.group(1), int(match.group(2))
    return None


async def print_progress(stage: str, percent: int) -> None:
    logger.debug("Генерация видео %s : %s", stage, percent)


async def get_video_fps(video_path: Path) -> int:
    """Возвращает фпс видео в виде числа"""
    command = [
        str(FFPROBE_PATH),
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=avg_frame_rate",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]

    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    stdout, stderr = await process.communicate()
    if process.returncode != 0:
        logger.warning("ffprobe не смог определить FPS (код %s): %s",
                       process.returncode, stderr.decode(errors="replace").strip())
        return 30

    stdout_decoded = stdout.decode(errors="replace").strip()
    try:
        # Fraction превращает строку вида "30/1" в дробь объект, а round в число
        fps = round(Fraction(stdout_decoded))
    except (ZeroDivisionError, ValueError):
        logger.warning("Не удалось распарсить FPS %r, использую 30", stdout_decoded)
        return 30

    return max(15, min(60, fps))


async def normalize_video_fps(input_video: Path, output_video: Path) -> None:
    """Приводит видео к фиксированному фпс"""
    fps = await get_video_fps(input_video)

    command = [
        str(FFMPEG_PATH),
        "-y",
        "-i", str(input_video),
        "-vf", f"fps={fps}",
        "-c:v", "libx264",
        "-crf", "18",
        "-preset", "veryfast",
        "-c:a", "copy",
        str(output_video),
    ]

    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )

    _, stderr = await process.communicate()
    if process.returncode != 0:
        raise RuntimeError(f"ffmpeg не смог перекодировать видео (код {process.returncode}): "
                           f"{stderr.decode(errors="replace").strip()}")
    if not output_video.is_file() or output_video.stat().st_size == 0:
        raise RuntimeError("ffmpeg не смог перекодировать видео - файл пуст или не существует")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode",
        choices=["many", "one", "reference"],
        default="many",
        help="режим сколько лиц будет заменено на видео",
    )
    args = parser.parse_args()

    output_path = get_output_name(OUTPUT_DIR)
    asyncio.run(run_facefusion(INPUT_DIR / "photo.jpg", INPUT_DIR / "video.mp4", output_path,
                               face_selector_mode=args.mode, on_progress=print_progress))
    logger.info(f"Результат сохранен в {OUTPUT_DIR} под именем {output_path.name}")
