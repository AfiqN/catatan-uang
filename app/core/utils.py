import re
from datetime import datetime, timedelta, timezone
from typing import List
from zoneinfo import ZoneInfo

from app.core.config import settings

CATEGORIES: List[str] = settings.category_list

_EMOJI_PATTERN = re.compile(r"[\U00010000-\U0010ffff\u2600-\u27ff\u2300-\u23ff]")


def get_categories() -> List[str]:
    """Mengembalikan daftar kategori pengeluaran yang dikonfigurasi di .env."""
    return settings.category_list


def get_wib_now() -> datetime:
    """Mengembalikan objek datetime saat ini dalam zona waktu Asia/Jakarta (WIB)."""
    try:
        return datetime.now(ZoneInfo("Asia/Jakarta"))
    except Exception:
        return datetime.now(timezone(timedelta(hours=7)))


def get_wib_date_str() -> str:
    """Mengembalikan tanggal hari ini (YYYY-MM-DD) dalam zona waktu WIB."""
    return get_wib_now().strftime("%Y-%m-%d")


def format_rupiah(val: int) -> str:
    """Memformat nominal integer menjadi format Rupiah bersih (contoh: Rp25.000 atau -Rp25.000)."""
    if val < 0:
        return f"-Rp{abs(val):,}".replace(",", ".")
    return f"Rp{val:,}".replace(",", ".")


def strip_emojis(text: str) -> str:
    """Menghapus seluruh emotikon/emoji agar output selalu teks murni."""
    if not text:
        return ""
    return _EMOJI_PATTERN.sub("", text).strip()
