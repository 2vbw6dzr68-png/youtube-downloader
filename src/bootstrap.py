"""دانلود و آماده‌سازی خودکار پیش‌نیازها: yt-dlp.exe و ffmpeg"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

YTDLP_URLS = [
    "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe",
]

FFMPEG_URLS = [
    "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "https://github.com/yt-dlp/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl-shared.zip",
]

USER_AGENT = "YouTubeDownloaderGUI/1.0"
CHUNK = 1 << 18
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0

MANUAL_HELP = (
    "اتصال به اینترنت یا دسترسی به GitHub برقرار نشد.\n\n"
    "راه‌حل‌ها:\n"
    "۱) اتصال اینترنت را بررسی کنید و دوباره برنامه را باز کنید.\n"
    "۲) اگر GitHub در دسترس نیست، فایل‌های yt-dlp.exe و ffmpeg.exe را از جای دیگری\n"
    "   دانلود کنید و با دکمه‌ی «ابزارها از پوشه‌ی دلخواه» به برنامه معرفی کنید."
)


def tools_present(bin_dir: Path) -> bool:
    return (bin_dir / "yt-dlp.exe").is_file() and (bin_dir / "ffmpeg.exe").is_file()


def app_dir() -> Path:
    """پوشه‌ای که فایل اجرایی برنامه در آن است (برای ابزارهای همراه)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


def copy_from(source: Path, bin_dir: Path) -> list[str]:
    """کپی کردن ابزارها از یک پوشه‌ی انتخاب‌شده توسط کاربر."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    copied: list[str] = []
    for name in ("yt-dlp.exe", "ffmpeg.exe", "ffprobe.exe",
                 "xray.exe", "v2ray.exe"):
        src = source / name
        dst = bin_dir / name
        if src.is_file() and not dst.is_file():
            shutil.copy2(src, dst)
            copied.append(name)
    return copied


def ytdlp_version(bin_dir: Path) -> str:
    exe = bin_dir / "yt-dlp.exe"
    if not exe.is_file():
        return ""
    try:
        result = subprocess.run(
            [str(exe), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
            creationflags=CREATE_NO_WINDOW,
        )
    except Exception:
        return ""
    text = (result.stdout or "").strip()
    return text.splitlines()[0] if text else ""


def apply_proxy_env(proxy: str) -> bool:
    """پروکسی HTTP(S) را به کتابخانه‌ی استاندارد معرفی می‌کند.

    urllib با SOCKS کار نمی‌کند، پس فقط برای پروکسی HTTP اعمال می‌شود؛
    در بقیه‌ی حالت‌ها باید VPN سیستمی روشن باشد.
    """
    proxy = (proxy or "").strip()
    if not proxy.lower().startswith(("http://", "https://")):
        return False
    os.environ["HTTP_PROXY"] = proxy
    os.environ["HTTPS_PROXY"] = proxy
    return True


def _download(url: str, dest: Path, on_progress) -> None:
    part = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=60) as response:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        with open(part, "wb") as handle:
            while True:
                chunk = response.read(CHUNK)
                if not chunk:
                    break
                handle.write(chunk)
                done += len(chunk)
                on_progress(done, total)
    os.replace(part, dest)


def _fetch(urls: list[str], dest: Path, log, progress, label: str) -> None:
    errors: list[str] = []
    for url in urls:
        try:
            log("دریافت %s از %s …" % (label, url.split("/")[2]))
            _download(url, dest, lambda done, total: progress(done, total, label))
            return
        except Exception as exc:  # noqa: BLE001 - هر خطایی باید منبع بعدی را امتحان کند
            errors.append("%s\n   %s" % (url, exc))
            log("این منبع ناموفق بود (%s). منبع بعدی امتحان می‌شود…" % exc)
    raise RuntimeError(
        "دانلود %s ممکن نشد.\n\n%s\n\n%s" % (label, "\n".join(errors), MANUAL_HELP)
    )


def fetch(urls: list[str], dest: Path, log, progress, label: str) -> None:
    """دریافت یک فایل از چند آدرس پشتیبان (برای بخش‌های دیگر برنامه)."""
    _fetch(urls, dest, log, progress, label)


def _extract_bin_from_zip(zip_path: Path, target: Path) -> list[str]:
    """همه‌ی فایل‌های داخل پوشه‌ی bin آرشیو را در target باز می‌کند."""
    extracted: list[str] = []
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            parts = Path(info.filename).parts
            if len(parts) < 2 or "bin" not in parts:
                continue
            if parts[-2] != "bin":
                continue
            name = parts[-1]
            with archive.open(info) as src, open(target / name, "wb") as dst:
                shutil.copyfileobj(src, dst)
            extracted.append(name)
    return extracted


def ensure(bin_dir: Path, log, progress, extra_tools_dir: str = "",
           proxy: str = "") -> None:
    """اطمینان از موجود بودن yt-dlp.exe و ffmpeg.exe، وگرنه دانلودشان می‌کند."""
    bin_dir.mkdir(parents=True, exist_ok=True)

    # اگر yt-dlp/ffmpeg همراه خود برنامه آمده باشد، همان استفاده می‌شود و
    # لازم نیست چیزی از اینترنت دانلود و اجرا شود (دیفندر حساس‌تر است).
    seeded = copy_from(app_dir(), bin_dir)
    if seeded:
        log("ابزارهای همراه برنامه استفاده شد: " + ", ".join(seeded))

    if proxy:
        if apply_proxy_env(proxy):
            log("دانلود ابزارها از طریق پروکسی %s انجام می‌شود." % proxy)
        else:
            log(
                "توجه: پروکسی %s از نوع SOCKS است و برای دانلود خودِ ابزارها "
                "قابل استفاده نیست؛ اگر دانلود ابزارها شکست خورد، VPN سیستمی را "
                "روشن کنید یا فایل‌ها را دستی معرفی کنید." % proxy
            )

    if extra_tools_dir:
        source = Path(extra_tools_dir)
        if source.is_dir():
            copied = copy_from(source, bin_dir)
            if copied:
                log("از پوشه‌ی انتخابی کپی شد: " + ", ".join(copied))

    ytdlp = bin_dir / "yt-dlp.exe"
    if ytdlp.is_file():
        log("yt-dlp از قبل موجود است (%s)." % (ytdlp_version(bin_dir) or "نسخه نامشخص"))
    else:
        log("yt-dlp پیدا نشد؛ دانلود می‌شود…")
        _fetch(YTDLP_URLS, ytdlp, log, progress, "yt-dlp")
        log("yt-dlp نصب شد (%s)." % (ytdlp_version(bin_dir) or "نسخه نامشخص"))

    ffmpeg = bin_dir / "ffmpeg.exe"
    if ffmpeg.is_file():
        log("ffmpeg از قبل موجود است.")
    else:
        log("ffmpeg پیدا نشد؛ دانلود می‌شود (حدود ۲۰۰ مگابایت، فقط یک‌بار)…")
        archive = bin_dir / "ffmpeg-download.zip"
        try:
            _fetch(FFMPEG_URLS, archive, log, progress, "ffmpeg")
            log("استخراج ffmpeg …")
            names = _extract_bin_from_zip(archive, bin_dir)
            log("استخراج شد: " + ", ".join(names))
        finally:
            for leftover in (archive, archive.with_name(archive.name + ".part")):
                try:
                    leftover.unlink()
                except OSError:
                    pass
        if not ffmpeg.is_file():
            raise RuntimeError(
                "فایل ffmpeg.exe بعد از استخراج پیدا نشد.\n\n" + MANUAL_HELP
            )
        log("ffmpeg نصب شد.")

    if not tools_present(bin_dir):
        raise RuntimeError("نصب ابزارها کامل نشد.\n\n" + MANUAL_HELP)


def update_ytdlp(bin_dir: Path, log, progress, proxy: str = "") -> str:
    """دانلود آخرین نسخه‌ی yt-dlp و برگرداندن شماره‌ی نسخه."""
    bin_dir.mkdir(parents=True, exist_ok=True)
    if proxy:
        apply_proxy_env(proxy)
    _fetch(YTDLP_URLS, bin_dir / "yt-dlp.exe", log, progress, "yt-dlp")
    return ytdlp_version(bin_dir)
