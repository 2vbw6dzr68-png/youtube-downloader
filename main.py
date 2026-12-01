"""نقطه‌ی ورود برنامه."""
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _enable_dpi_awareness() -> None:
    """متن واضح (بدون تاری) روی نمایشگرهای با مقیاس بالا در ویندوز."""
    if os.name != "nt":
        return
    import ctypes

    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


if __name__ == "__main__":
    _enable_dpi_awareness()

    from src.app import main

    main()
