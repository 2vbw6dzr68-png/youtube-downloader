"""ساخت دستور yt-dlp و اجرای آن همراه با گزارش پیشرفت."""
from __future__ import annotations

import os
import re
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

QUALITY_LABELS = [
    ("بهترین کیفیت موجود", "best"),
    ("2160p (4K)", "2160"),
    ("1440p (2K)", "1440"),
    ("1080p (Full HD)", "1080"),
    ("720p (HD)", "720"),
    ("480p", "480"),
    ("360p", "360"),
]

RE_ITEM = re.compile(r"Downloading item (\d+) of (\d+)")
RE_PERCENT = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")
RE_SPEED = re.compile(r"at\s+(\d+(?:\.\d+)?\s*\S+/s)")
RE_ETA = re.compile(r"ETA\s+(\d+(?::\d+)+)")


@dataclass
class Options:
    url: str
    output_dir: Path
    quality: str = "best"          # best | 2160 | 1440 | 1080 | 720 | 480 | 360
    mode: str = "video"            # video | audio
    container: str = "mp4"         # mp4 | mkv
    audio_format: str = "mp3"      # mp3 | m4a
    playlist: bool = False
    item_start: str = ""
    item_end: str = ""
    subtitles: bool = False
    # --- ادامه‌ی دانلود ---
    resume: bool = True
    archive_path: str = ""
    # --- عبور از فیلترینگ ---
    proxy: str = ""
    force_ipv6: bool = False


def build_command(bin_dir: Path, opts: Options) -> list[str]:
    cmd: list[str] = [
        str(bin_dir / "yt-dlp.exe"),
        "--newline",
        "--no-colors",
        "--encoding",
        "utf-8",
        "--windows-filenames",
        "--ffmpeg-location",
        str(bin_dir),
        "--retries",
        "10",
        "--fragment-retries",
        "10",
        "--socket-timeout",
        "30",
        "--concurrent-fragments",
        "4",
        "-P",
        str(opts.output_dir),
    ]

    # ادامه‌ی فایل نیمه‌تمام: yt-dlp با .part از همان‌جا که مانده ادامه می‌دهد.
    if opts.resume:
        cmd += ["--continue"]
    else:
        cmd += ["--no-continue"]

    # فهرست آیتم‌های دانلودشده، برای اینکه پلی‌لیست از اول شروع نشود.
    if opts.archive_path:
        cmd += ["--download-archive", opts.archive_path]

    # عبور از فیلترینگ: تونل کاربر، یا اجبار مسیر IPv6.
    if opts.proxy:
        cmd += ["--proxy", opts.proxy]
    if opts.force_ipv6:
        cmd += ["--force-ipv6"]

    if opts.playlist:
        cmd += ["--yes-playlist", "--ignore-errors"]
        start = opts.item_start.strip()
        end = opts.item_end.strip()
        if start or end:
            cmd += ["-I", "%s:%s" % (start or "1", end)]
        cmd += ["-o", "%(playlist_title|Playlist)s/%(title)s [%(id)s].%(ext)s"]
    else:
        cmd += ["--no-playlist", "-o", "%(title)s [%(id)s].%(ext)s"]

    if opts.mode == "audio":
        cmd += [
            "-f",
            "ba/b",
            "-x",
            "--audio-format",
            opts.audio_format,
            "--audio-quality",
            "0",
        ]
    else:
        if opts.quality == "best":
            fmt = "bv*+ba/b"
        else:
            fmt = "bv*[height<=%s]+ba/b[height<=%s]/b" % (opts.quality, opts.quality)
        cmd += ["-f", fmt]
        if opts.container == "mkv":
            cmd += ["--merge-output-format", "mkv"]
        else:
            cmd += ["--merge-output-format", "mp4/mkv"]

    if opts.subtitles:
        cmd += [
            "--write-subs",
            "--write-auto-subs",
            "--sub-langs",
            "fa,en",
            "--embed-subs",
        ]

    cmd.append(opts.url)
    return cmd


def run(
    bin_dir: Path,
    opts: Options,
    on_line,
    on_progress,
    stop_event: threading.Event,
) -> int:
    """اجرای yt-dlp و برگرداندن کد خروج."""
    cmd = build_command(bin_dir, opts)
    on_line("$ " + " ".join(cmd))

    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=CREATE_NO_WINDOW,
        cwd=str(opts.output_dir) if opts.output_dir.is_dir() else None,
    )

    item_index = 0
    item_total = 0
    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            if stop_event.is_set() and proc.poll() is None:
                proc.terminate()
            line = raw.rstrip("\r\n")
            if not line.strip():
                continue
            on_line(line)

            match = RE_ITEM.search(line)
            if match:
                item_index = max(1, int(match.group(1)))
                item_total = int(match.group(2))
                continue

            match = RE_PERCENT.search(line)
            if not match:
                continue

            percent = float(match.group(1))
            if item_total > 1:
                fraction = ((item_index - 1) + percent / 100.0) / item_total
                text = "آیتم %d از %d — %.1f%%" % (item_index, item_total, percent)
            else:
                fraction = percent / 100.0
                text = "%.1f%%" % percent

            speed = RE_SPEED.search(line)
            if speed:
                text += "  |  سرعت %s" % speed.group(1)
            eta = RE_ETA.search(line)
            if eta:
                text += "  |  باقی‌مانده %s" % eta.group(1)

            on_progress(max(0.0, min(1.0, fraction)), text)
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        else:
            proc.wait()

    return proc.returncode or 0
