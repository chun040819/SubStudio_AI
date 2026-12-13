import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import dotenv_values

REPO_ROOT = Path(__file__).resolve().parents[2]
# Served to the browser and handed to libass, so preview and burn-in share fonts.
FONTS_DIR = REPO_ROOT / "backend" / "fonts"
DEFAULT_MAX_UPLOAD_BYTES = 2_000_000_000
DEFAULT_MAX_DURATION_SEC = 7_200
FFMPEG_FULL = Path("/opt/homebrew/opt/ffmpeg-full/bin")


@dataclass(frozen=True)
class Settings:
    api_key: str
    api_base_url: str
    asr_model: str
    llm_model: str
    ffmpeg_bin: str
    ffprobe_bin: str
    data_dir: Path
    retry_delay_sec: float = 1.0
    """Wait before the first inference retry; doubles each time."""
    vision_model: str = "Nkust"
    semantic_model: str = "Nkust"
    planning_model: str = "Nkust"
    alignment_model: str = "Aligner"
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES
    max_duration_sec: int = DEFAULT_MAX_DURATION_SEC


def _default_bin(name: str) -> str:
    keg = FFMPEG_FULL / name
    return str(keg) if keg.exists() else name


def load_settings() -> Settings:
    """Read the repo-root `.env`; real environment variables win."""
    env = {**dotenv_values(REPO_ROOT / ".env"), **os.environ}

    def value(name: str, default: str) -> str:
        return env.get(name) or default

    def positive_int(name: str, default: int) -> int:
        try:
            number = int(value(name, str(default)))
        except ValueError:
            number = 0
        if number <= 0:
            raise ValueError(f"{name} must be a positive integer")
        return number

    data_dir = Path(value("DATA_DIR", "./data"))
    return Settings(
        max_upload_bytes=positive_int("MAX_UPLOAD_BYTES", DEFAULT_MAX_UPLOAD_BYTES),
        max_duration_sec=positive_int("MAX_DURATION_SEC", DEFAULT_MAX_DURATION_SEC),
        api_key=value("API_KEY", ""),
        api_base_url=value("API_BASE_URL", "https://www.iai.nkust.edu.tw/aihub/v1"),
        asr_model=value("ASR_MODEL", "Asr"),
        llm_model=value("LLM_MODEL", "Furen-std"),
        vision_model=value("VISION_MODEL", "Nkust"),
        semantic_model=value("SEMANTIC_MODEL", "Nkust"),
        planning_model=value("PLANNING_MODEL", "Nkust"),
        alignment_model=value("ALIGNMENT_MODEL", "Aligner"),
        ffmpeg_bin=value("FFMPEG_BIN", _default_bin("ffmpeg")),
        ffprobe_bin=value("FFPROBE_BIN", _default_bin("ffprobe")),
        data_dir=data_dir if data_dir.is_absolute() else REPO_ROOT / data_dir,
    )


@lru_cache
def get_settings() -> Settings:
    return load_settings()
