import calendar
import re
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

from app.core.config import settings

DEFAULT_CATEGORIES = [
    "Makanan & Minuman",
    "Transportasi",
    "Tempat Tinggal & Kos",
    "Tagihan & Langganan",
    "Kebutuhan Personal",
    "Belanja Pribadi",
    "Keluarga",
    "Lain-lain",
]


def get_categories() -> list[str]:
    """Mengambil daftar kategori aktif (dari settings.category_list jika tersedia)."""
    cats = getattr(settings, "category_list", None)
    return list(cats) if cats else list(DEFAULT_CATEGORIES)


CATEGORIES = get_categories()

_EMOJI_PATTERN = re.compile(r"[\U00010000-\U0010ffff\u2600-\u27ff\u2300-\u23ff]")

MONTH_NAMES_ID = {
    1: "Januari",
    2: "Februari",
    3: "Maret",
    4: "April",
    5: "Mei",
    6: "Juni",
    7: "Juli",
    8: "Agustus",
    9: "September",
    10: "Oktober",
    11: "November",
    12: "Desember",
}

_MONTH_ALIASES = {
    "januari": 1, "january": 1, "jan": 1,
    "februari": 2, "february": 2, "feb": 2,
    "maret": 3, "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "mei": 5, "may": 5,
    "juni": 6, "june": 6, "jun": 6,
    "juli": 7, "july": 7, "jul": 7,
    "agustus": 8, "august": 8, "agu": 8, "ags": 8, "aug": 8,
    "september": 9, "sept": 9, "sep": 9,
    "oktober": 10, "october": 10, "okt": 10, "oct": 10,
    "november": 11, "nov": 11, "nopember": 11, "nop": 11,
    "desember": 12, "december": 12, "des": 12, "dec": 12,
}

_MONTH_WORD_RE = re.compile(
    r"\b(" + "|".join(sorted(_MONTH_ALIASES.keys(), key=len, reverse=True)) + r")(?:\s+(\d{4}))?\b",
    re.IGNORECASE,
)


def extract_year_month_from_text(text: str, ref_date: Optional[datetime] = None) -> Optional[str]:
    """Mengekstrak periode YYYY-MM dari frasa bulan (mis. 'bulan ini', 'bulan lalu', 'desember')."""
    if not text:
        return None
    ref = ref_date or get_wib_now()
    lower = text.lower()

    if "bulan ini" in lower or "this month" in lower:
        return f"{ref.year:04d}-{ref.month:02d}"

    if "bulan lalu" in lower or "bulan kemarin" in lower or "last month" in lower:
        year = ref.year - 1 if ref.month == 1 else ref.year
        month = 12 if ref.month == 1 else ref.month - 1
        return f"{year:04d}-{month:02d}"

    match = _MONTH_WORD_RE.search(lower)
    if match:
        month = _MONTH_ALIASES[match.group(1).lower()]
        year = int(match.group(2)) if match.group(2) else ref.year
        return f"{year:04d}-{month:02d}"

    return None


def parse_month_name_to_ym(month_text: str) -> Optional[str]:
    """Mengubah label seperti 'November 2026' atau 'December 2026' menjadi '2026-11'."""
    if not month_text:
        return None
    s = str(month_text).strip()
    iso_match = re.match(r"^(\d{4})-(0[1-9]|1[0-2])$", s)
    if iso_match:
        return s
    match = _MONTH_WORD_RE.search(s.lower())
    if match and match.group(2):
        return f"{int(match.group(2)):04d}-{_MONTH_ALIASES[match.group(1).lower()]:02d}"
    return None


def format_ym_indonesian(ym: str) -> str:
    """Memformat '2026-12' menjadi 'Desember 2026'."""
    try:
        year_s, month_s = ym.split("-", 1)
        return f"{MONTH_NAMES_ID[int(month_s)]} {int(year_s)}"
    except Exception:
        return ym


def month_date_range(ym: str) -> Tuple[str, str]:
    """Mengembalikan tuple (YYYY-MM-01, YYYY-MM-last_day) untuk bulan tertentu."""
    year_s, month_s = ym.split("-", 1)
    year, month = int(year_s), int(month_s)
    last_day = calendar.monthrange(year, month)[1]
    return f"{year:04d}-{month:02d}-01", f"{year:04d}-{month:02d}-{last_day:02d}"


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
