"""مسیرهای برنامه و ذخیره/بازیابی تنظیمات."""
from __future__ import annotations

import json
import os
from pathlib import Path

APP_NAME = "YouTubeDownloader"

DEFAULTS = {
    "output_dir": "",
    "quality": "best",
    "mode": "video",
    "container": "mp4",
    "audio_format": "mp3",
    "playlist": False,
    "subtitles": False,
    "tools_dir": "",
    "connection": "auto",   # auto | direct | proxy
    "proxy": "",
    "force_ipv6": False,
    "resume": True,
    "use_archive": True,
    "last_job": {},
    "spider_max": "500",
    "spider_deep": "12",
    "spider_sort": "score",
    "node_limit": "400",
    "node_sources": [],
}


def data_dir() -> Path:
    """پوشه‌ی داده‌های برنامه در LOCALAPPDATA (قابل نوشتن و پایدار)."""
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / ".local" / "share"
    path = root / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def bin_dir() -> Path:
    """پوشه‌ای که yt-dlp.exe و ffmpeg.exe در آن نصب می‌شوند."""
    path = data_dir() / "bin"
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_output_dir() -> Path:
    return Path.home() / "Downloads" / "YouTube"


def archive_file() -> Path:
    """فهرست آیتم‌هایی که قبلاً دانلود شده‌اند (برای ادامه‌ی پلی‌لیست)."""
    return data_dir() / "archive.txt"


def settings_path() -> Path:
    return data_dir() / "settings.json"


def load() -> dict:
    cfg = dict(DEFAULTS)
    try:
        raw = json.loads(settings_path().read_text("utf-8"))
        if isinstance(raw, dict):
            for key in DEFAULTS:
                if key in raw:
                    cfg[key] = raw[key]
    except (OSError, ValueError):
        pass
    if not cfg.get("output_dir"):
        cfg["output_dir"] = str(default_output_dir())
    return cfg


def save(cfg: dict) -> None:
    try:
        settings_path().write_text(
            json.dumps(cfg, ensure_ascii=False, indent=2), "utf-8"
        )
    except OSError:
        pass
