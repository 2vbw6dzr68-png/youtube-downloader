"""نوشتن Defender.txt (راهنمای متن ساده) که کنار خروجی‌ها منتشر می‌شود."""
from __future__ import annotations

import sys
from pathlib import Path

TEXT = """اگر ویندوز دیفندر فایل را پاک می‌کند
=====================================

راه اول (بدون هیچ کار اضافه): نسخه‌ی «بدون فایل اجرایی» را بردارید
-------------------------------------------------------------------
YouTubeDownloader-source.zip را دانلود کنید، از زیپ خارج کنید و Start.cmd را
دوبار کلیک کنید.

در این بسته هیچ فایل exeای از ما نیست؛ فقط کد برنامه است. ویندوز چیزی برای
ویروس شناختن ندارد. اگر پایتون روی سیستم نباشد، Start.cmd یک‌بار و به‌طور
خودکار پایتون رسمی را نصب می‌کند (چند دقیقه، با اینترنت) و بعد پنجره‌ی برنامه
باز می‌شود. از آن به بعد هر بار فقط Start.cmd را بزنید.

راه دوم (اگر حتماً exe می‌خواهید)
--------------------------------
این برنامه امضای دیجیتال ندارد و هر فایل exeای که خودتان می‌سازید برای ویندوز
«ناشناس» است؛ همین باعث هشدار یا حذف می‌شود. دو راه واقعی:

۱) امضای دیجیتال رایگان برای پروژه‌های اوپن‌سورس:
   https://signpath.org/apply
   (گواهی روی HSM نگه داشته می‌شود و در گیت‌هاب اکشن‌ها امضا می‌شود)
   یا Azure Trusted Signing (اشتراک ماهانه).

۲) معرفی فایل به‌عنوان «تشخیص اشتباه» در سایت مایکروسافت؛ معمولاً ۱ تا ۳ روز
   بعد دیگر پاک نمی‌شود:
   https://www.microsoft.com/en-us/wdsi/filesubmission

تا آن زمان، برای exe:
- نسخه‌ی YouTubeDownloader-fast.zip را بردارید (نه portable.exe)، کامل از
  حالت فشرده خارج کنید و پوشه را جایی ثابت بگذارید، مثل
  C:\\Apps\\YouTubeDownloader
- PowerShell را راست‌کلیک کنید و «Run as administrator» را بزنید، سپس:

  Add-MpPreference -ExclusionPath 'C:\\Apps\\YouTubeDownloader'
  Add-MpPreference -ExclusionPath "%LOCALAPPDATA%\\YouTubeDownloader"

- اگر فایل قفل شده: Properties <- Unblock، یا در PowerShell:
  Unblock-File 'C:\\Apps\\YouTubeDownloader\\YouTubeDownloader.exe'

داخل برنامه هم دکمه‌ی «اگر ویندوز پاکش کرد…» در نوار پایین، همین فرمان استثنا
را با مسیر واقعی برنامه در کلیپ‌بورد می‌گذارد.

برای هشدار «Windows protected your PC»: More info <- Run anyway.
"""


def main(argv: list[str]) -> int:
    target = Path(argv[1]) if len(argv) > 1 else Path("Defender.txt")
    target.write_text(TEXT, encoding="utf-8")
    print("written: %s (%d bytes)" % (target, target.stat().st_size))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
