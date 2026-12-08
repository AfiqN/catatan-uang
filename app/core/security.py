import hmac
import logging
import re
import time
from collections import deque
from typing import Deque, Dict, List, Set

from app.core.utils import strip_emojis
from app.models import ExpenseAction, ParsedExpense

logger = logging.getLogger(__name__)

_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

MAX_AMOUNT_RUPIAH = 1_000_000_000  # Rp1 miliar per item guard
MAX_ITEMS_PER_MESSAGE = 20
MAX_ITEM_NAME_LEN = 150
MAX_NOTES_LEN = 300
MIN_SHEET_DATA_ROW = 6


def normalize_phone_identifier(raw: str) -> str:
    """Menormalisasi nomor/JID WhatsApp menjadi digit murni untuk pencocokan allowlist."""
    if not raw:
        return ""
    base = raw.split("@")[0].split(":")[0]
    digits = re.sub(r"\D", "", base)
    return digits


def parse_allowed_numbers(csv_str: str) -> Set[str]:
    """Mem-parsing daftar nomor yang diizinkan dari string koma-separated."""
    if not csv_str:
        return set()
    result: Set[str] = set()
    for part in csv_str.split(","):
        norm = normalize_phone_identifier(part.strip())
        if norm:
            result.add(norm)
    return result


def is_sender_allowed(sender: str, allowed_numbers_csv: str) -> bool:
    """
    Memeriksa apakah pengirim masuk daftar allowlist.
    Jika ALLOWED_NUMBERS kosong, semua pengirim diizinkan (mode dev/default).
    """
    allowed = parse_allowed_numbers(allowed_numbers_csv)
    if not allowed:
        return True
    norm_sender = normalize_phone_identifier(sender)
    return bool(norm_sender) and (norm_sender in allowed)


def verify_secret(provided: str, expected: str) -> bool:
    """Perbandingan secret constant-time untuk mencegah timing attack."""
    if not expected:
        return True
    if not provided:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def sanitize_user_text(text: str, max_length: int = 1000) -> str:
    """Membersihkan karakter kontrol berbahaya dan membatasi panjang pesan input."""
    if not text:
        return ""
    cleaned = _CONTROL_CHARS_RE.sub("", text).strip()
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length]
    return cleaned


def sanitize_spreadsheet_cell(value: str) -> str:
    """
    Mencegah Spreadsheet Formula Injection (CSV/Excel/Google Sheets Injection).
    Teks yang diawali '=', '+', '-', '@', tab, atau CR diberi prefix apostrof (').
    """
    if not value:
        return ""
    text = str(value)
    stripped = text.lstrip()
    if stripped and stripped[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


def validate_and_sanitize_parsed(
    parsed: ParsedExpense,
    valid_categories: List[str],
    default_date: str
) -> ParsedExpense:
    """
    Validasi Defense-in-Depth terhadap output LLM (anti prompt-injection & anomali data):
    - Batasi jumlah item per pesan
    - Validasi nominal (positif & wajar)
    - Paksa kategori agar selalu termasuk daftar resmi
    - Validasi format tanggal YYYY-MM-DD
    - Lindungi baris header Sheets (target_row >= 6)
    - Sanitasi sel dari Formula Injection
    """
    valid_cat_map = {c.lower(): c for c in valid_categories}
    fallback_cat = valid_categories[-1] if valid_categories else "Lain-lain"

    # 1. Validasi daftar items
    sanitized_items = []
    for itm in (parsed.items or [])[:MAX_ITEMS_PER_MESSAGE]:
        itm.item = sanitize_spreadsheet_cell(strip_emojis(itm.item or ""))[:MAX_ITEM_NAME_LEN]
        itm.notes = sanitize_spreadsheet_cell(strip_emojis(itm.notes or ""))[:MAX_NOTES_LEN]

        # Validasi tanggal
        if not itm.date or not _ISO_DATE_RE.match(itm.date.strip()):
            itm.date = default_date
        else:
            itm.date = itm.date.strip()

        # Validasi nominal
        if itm.amount < 0:
            itm.amount = 0
        elif itm.amount > MAX_AMOUNT_RUPIAH:
            logger.warning(f"Nominal melebihi batas wajar ({itm.amount}), dibatasi/ditolak.")
            itm.amount = 0

        # Validasi kategori (khusus pengeluaran)
        if parsed.action in (ExpenseAction.CREATE, ExpenseAction.UPDATE):
            cat_key = (itm.category or "").strip().lower()
            itm.category = valid_cat_map.get(cat_key, fallback_cat)

        # Validasi target_row (baris 1-5 adalah header spreadsheet)
        if itm.target_row is not None and itm.target_row < MIN_SHEET_DATA_ROW:
            logger.warning(f"target_row tidak valid ({itm.target_row} < {MIN_SHEET_DATA_ROW}), direset ke None.")
            itm.target_row = None

        # Untuk CREATE / INCOME, skip item yang nominalnya <= 0
        if parsed.action in (ExpenseAction.CREATE, ExpenseAction.INCOME) and itm.amount <= 0:
            continue

        sanitized_items.append(itm)

    parsed.items = sanitized_items

    # Jika CREATE/INCOME tidak menyisakan item valid, turunkan ke CLARIFY
    if parsed.action in (ExpenseAction.CREATE, ExpenseAction.INCOME) and not parsed.items:
        parsed.action = ExpenseAction.CLARIFY
        parsed.is_valid = False
        if not parsed.clarification_needed:
            parsed.clarification_needed = "Nominal transaksi tidak valid atau belum terbaca. Mohon periksa kembali pesan Anda."

    # 2. Validasi filter kategori untuk REPORT / QUERY
    if parsed.report_category:
        cat_key = parsed.report_category.strip().lower()
        if cat_key in valid_cat_map:
            parsed.report_category = valid_cat_map[cat_key]
        else:
            # Coba substring match terhadap kategori resmi
            matched = next((c for c in valid_categories if cat_key in c.lower()), None)
            parsed.report_category = matched

    # 3. Validasi tanggal query & bulan laporan
    for field_name in ("query_date", "query_start_date", "query_end_date"):
        val = getattr(parsed, field_name, None)
        if val and not _ISO_DATE_RE.match(val.strip()):
            setattr(parsed, field_name, None)

    if parsed.report_month:
        val = parsed.report_month.strip()
        parsed.report_month = val if _ISO_MONTH_RE.match(val) else None

    if parsed.query_keyword:
        parsed.query_keyword = strip_emojis(parsed.query_keyword)[:100]

    if parsed.clarification_needed:
        parsed.clarification_needed = strip_emojis(parsed.clarification_needed)[:600]

    return parsed


class RateLimiter:
    """Sliding-window rate limiter per pengirim (in-memory, ringan, anti-flood)."""

    def __init__(self, max_requests: int = 20, window_seconds: int = 60, max_tracked_senders: int = 500):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_tracked_senders = max_tracked_senders
        self._hits: Dict[str, Deque[float]] = {}

    def is_allowed(self, sender: str, max_requests_override: int = 0) -> bool:
        limit = max_requests_override if max_requests_override > 0 else self.max_requests
        if limit <= 0:
            return True

        now = time.monotonic()
        key = normalize_phone_identifier(sender) or sender or "anonymous"

        if key not in self._hits:
            if len(self._hits) >= self.max_tracked_senders:
                # Buang entry paling lama
                oldest_key = next(iter(self._hits))
                self._hits.pop(oldest_key, None)
            self._hits[key] = deque()

        dq = self._hits[key]
        cutoff = now - self.window_seconds
        while dq and dq[0] < cutoff:
            dq.popleft()

        if len(dq) >= limit:
            return False

        dq.append(now)
        return True

    def reset(self, sender: str = ""):
        if sender:
            key = normalize_phone_identifier(sender) or sender
            self._hits.pop(key, None)
        else:
            self._hits.clear()


rate_limiter = RateLimiter()
