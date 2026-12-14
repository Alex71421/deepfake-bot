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

BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / "data" / "output"
INPUT_DIR = BASE_DIR / "data" / "input"
FACEFUSION_TIMEOUT = 30 * 60
FACEFUSION_ENV_DIR = FACEFUSION_PYTHON.parent
FFMPEG_PATH = FACEFUSION_ENV_DIR / "Library" / "bin" / "ffmpeg.exe"
FFPROBE_PATH = FACEFUSION_ENV_DIR / "Library" / "bin" / "ffprobe.exe"
