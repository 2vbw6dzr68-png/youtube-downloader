"""ساخت آیکون برنامه به‌صورت خالص پایتونی (بدون کتابخانه‌ی بیرونی).

آیکون پیش‌فرض PyInstaller خودش یکی از نشانه‌هایی است که برخی موتورهای
شناسایی، فایل را مشکوک می‌بینند؛ یک آیکون اختصاصی این هشدار را کم می‌کند.

استفاده در خط فرمان:  python tools/make_icon.py build/icon.ico
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

SIZE = 256


def _in_round_rect(x: float, y: float, size: float, radius: float) -> bool:
    centre_x = min(max(x, radius), size - radius)
    centre_y = min(max(y, radius), size - radius)
    dx = x - centre_x
    dy = y - centre_y
    return dx * dx + dy * dy <= radius * radius


def _in_arrow(x: float, y: float) -> bool:
    """فلش رو به پایین (نماد دانلود) در مختصات ۰..۱."""
    if 0.44 <= x <= 0.56 and 0.18 <= y <= 0.46:  # بدنه
        return True
    if 0.46 <= y <= 0.74:  # سر مثلث
        half = (y - 0.46) / (0.74 - 0.46) * 0.22 + 0.07
        if abs(x - 0.5) <= half:
            return True
    if 0.30 <= x <= 0.70 and 0.80 <= y <= 0.88:  # خط زیرین
        return True
    return False


def render(size: int = SIZE) -> tuple[bytes, bytes]:
    """پیکسل‌های BGRA از بالا به پایین برمی‌گرداند (ردیف اول = بالا)."""
    radius = size * 0.22
    rows = []
    for pixel_y in range(size):
        row = bytearray()
        for pixel_x in range(size):
            x = pixel_x + 0.5
            y = pixel_y + 0.5
            if not _in_round_rect(x, y, size, radius):
                row += b"\x00\x00\x00\x00"
                continue
            shade = pixel_y / max(size - 1, 1)
            blue = int(238 - 40 * shade)
            green = int(116 - 34 * shade)
            red = int(35 + 22 * shade)
            if _in_arrow(x / size, y / size):
                row += bytes((255, 255, 255, 255))
            else:
                row += bytes((blue, green, red, 255))
        rows.append(bytes(row))
    return b"".join(rows), bytes(len(rows[0]) // 4 * 4)


def build_ico(path: Path) -> None:
    top_down, _ = render()
    width = SIZE
    height = SIZE
    # ICO پیکسل‌ها را از پایین به بالا و به‌صورت BGRA می‌خواهد
    row_bytes = width * 4
    flipped = b"".join(
        top_down[start:start + row_bytes]
        for start in range(row_bytes * (height - 1), -1, -row_bytes)
    )
    mask_row = ((width + 31) // 32) * 4
    mask = bytes(mask_row * height)

    header = struct.pack("<IiiHHIIiiII", 40, width, height * 2, 1, 32, 0,
                         len(flipped), 0, 0, 0, 0)
    image = header + flipped + mask

    icon_dir = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(image),
                        len(icon_dir) + 16)

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(icon_dir + entry + image)


def main(argv: list[str]) -> int:
    target = Path(argv[1]) if len(argv) > 1 else Path("build/icon.ico")
    build_ico(target)
    print("آیکون ساخته شد: %s (%d بایت)" % (target, target.stat().st_size))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
