"""نوشتن Defender.txt (راهنمای متن ساده) که کنار خروجی‌ها منتشر می‌شود."""
from __future__ import annotations

import sys
from pathlib import Path

TEXT = """اگر ویندوز دیفندر فایل را پاک می‌کند
=====================================

این برنامه امضای دیجیتال ندارد، پس ویندوز ممکن است آن را ناشناس بداند.
ترتیب کارهایی که واقعاً جواب می‌دهد:

۱) نسخه‌ی YouTubeDownloader-fast.zip را بردارید (نه portable.exe)، کامل از
   حالت فشرده خارج کنید و پوشه را جایی بگذارید که تغییر ندهید، مثل
   C:\\Apps\\YouTubeDownloader — بعد YouTubeDownloader.exe را اجرا کنید.

۲) PowerShell را راست‌کلیک کنید و «Run as administrator» را بزنید، سپس این دو
   خط را با مسیر خودتان بچسبانید و Enter بزنید:

   Add-MpPreference -ExclusionPath 'C:\\Apps\\YouTubeDownloader'
   Add-MpPreference -ExclusionPath "%LOCALAPPDATA%\\YouTubeDownloader"

۳) اگر ویندوز فایل را قفل کرده، Properties <- Unblock را بزنید، یا در
   PowerShell:

   Unblock-File 'C:\\Apps\\YouTubeDownloader\\YouTubeDownloader.exe'

۴) برای رفع همیشگی، فایل را در سایت مایکروسافت به‌عنوان «تشخیص اشتباه»
   معرفی کنید؛ معمولاً ۱ تا ۳ روز بعد دیگر پاک نمی‌شود:
   https://www.microsoft.com/en-us/wdsi/filesubmission

۵) راه قطعی، امضای دیجیتال فایل (Code Signing Certificate) است.

داخل برنامه هم دکمه‌ی «اگر ویندوز پاکش کرد…» در نوار پایین، همین فرمان را با
مسیر واقعی برنامه در کلیپ‌بورد می‌گذارد.

اگر فایل پاک شد، برنامه را دوباره از Releases دانلود کنید؛ چیزی از تنظیمات
برنامه روی اینترنت ذخیره نمی‌شود و فایل‌های دانلودشده در پوشه‌ی خروجی
دست‌نخورده می‌مانند.

برای هشدار «Windows protected your PC»: More info <- Run anyway.
"""


def main(argv: list[str]) -> int:
    target = Path(argv[1]) if len(argv) > 1 else Path("Defender.txt")
    target.write_text(TEXT, encoding="utf-8")
    print("written: %s (%d bytes)" % (target, target.stat().st_size))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
