import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

FACEFUSION_DIRECTORY = os.getenv("FACEFUSION_DIRECTORY")
if not FACEFUSION_DIRECTORY:
    raise RuntimeError("FACEFUSION_DIRECTORY пустой в .env")
FACEFUSION_DIRECTORY = Path(FACEFUSION_DIRECTORY)

FACEFUSION_PYTHON = os.getenv("FACEFUSION_PYTHON")
if not FACEFUSION_PYTHON:
    raise RuntimeError("FACEFUSION_PYTHON пустой в .env")
FACEFUSION_PYTHON = Path(FACEFUSION_PYTHON)

REDIS_URL = os.getenv("REDIS_URL")
if not REDIS_URL:
    raise RuntimeError("REDIS_URL пустой в .env")

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN пустой в .env")

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / "data" / "output"
INPUT_DIR = BASE_DIR / "data" / "input"
FACEFUSION_TIMEOUT = 30 * 60
FACEFUSION_ENV_DIR = FACEFUSION_PYTHON.parent
FFMPEG_PATH = FACEFUSION_ENV_DIR / "Library" / "bin" / "ffmpeg.exe"
FFPROBE_PATH = FACEFUSION_ENV_DIR / "Library" / "bin" / "ffprobe.exe"
JOBS_DIR = BASE_DIR / "data" / "jobs"
FILE_UPLOAD_TIMEOUT = 10 * 60
UPDATE_PERCENT_TIME = 3
SOURCE_FILENAME = "source.jpg"
TARGET_FILENAME = "target.mp4"
OUTPUT_FILENAME = "result.mp4"
REDIS_HEARTBEAT_DEATH_INTERVAL = 30
REDIS_HEARTBEAT_UPDATE_INTERVAL = 10