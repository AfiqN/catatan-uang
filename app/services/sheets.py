import asyncio
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

import gspread
import httpx
from google.oauth2.service_account import Credentials

from app.core.config import settings
from app.core.security import sanitize_spreadsheet_cell
from app.core.utils import get_wib_now
from app.models import ExpenseItem

logger = logging.getLogger(__name__)


def _with_webhook_secret(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Menyertakan shared secret webhook bila dikonfigurasi di .env."""
    if settings.webhook_secret:
        payload["secret"] = settings.webhook_secret
    return payload

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

SHEETS_TIMEOUT = httpx.Timeout(30.0, connect=10.0)

_SEARCH_STOPWORDS = frozenset({
    "kapan", "terakhir", "saya", "beli", "ada", "pernah", "catatan", "riwayat",
    "berapa", "kali", "isi", "pengeluaran", "transaksi", "ya", "sih", "kah",
    "dong", "aja", "apa", "saja", "breakdown", "list", "rincian", "detail",
})


def filter_transactions_by_query(
    transactions: List[Dict[str, Any]],
    query: str
) -> List[Dict[str, Any]]:
    """
    Memfilter transaksi berdasarkan kecocokan kata kunci pada item, kategori, dan catatan
    (tidak mencocokkan raw_text gabungan multi-transaksi agar baris lain tidak ikut terbawa).
    """
    q = (query or "").lower().strip()
    if not q:
        return transactions

    terms = [w.strip() for w in q.split() if w.strip() and w.strip() not in _SEARCH_STOPWORDS and len(w.strip()) > 1]
    if not terms:
        terms = [q]

    matched = []
    for tx in transactions:
        searchable = " ".join([
            str(tx.get("item") or ""),
            str(tx.get("category") or ""),
            str(tx.get("notes") or ""),
        ]).lower()
        if all(term in searchable for term in terms):
            matched.append(tx)
    return matched


class GoogleSheetsService:
    def __init__(self):
        self._client: Optional[gspread.Client] = None

    def _get_client(self) -> Optional[gspread.Client]:
        if self._client is not None:
            return self._client

        creds_path = settings.google_service_account_file
        if not os.path.exists(creds_path):
            return None

        try:
            credentials = Credentials.from_service_account_file(
                creds_path,
                scopes=SCOPES
            )
            self._client = gspread.authorize(credentials)
            return self._client
        except Exception as exc:
            logger.error(f"Gagal inisialisasi gspread client: {exc}")
            return None

    async def append_expenses(
        self,
        items: List[ExpenseItem],
        raw_text: str,
        sender_number: str
    ) -> Tuple[bool, List[int]]:
        """
        Menambahkan 1 atau lebih transaksi baru ke Google Sheets (action: CREATE) dalam 1 batch request non-blocking.
        """
        if not items:
            return False, []

        now_str = get_wib_now().strftime("%Y-%m-%d %H:%M:%S")
        safe_raw = sanitize_spreadsheet_cell(raw_text)

        # 1. Apps Script Webhook (Batch 1 HTTP request)
        if settings.google_sheet_webhook_url:
            batch_items = [
                {
                    "timestamp": now_str,
                    "date": itm.date,
                    "item": sanitize_spreadsheet_cell(itm.item),
                    "category": itm.category,
                    "amount": itm.amount,
                    "notes": sanitize_spreadsheet_cell(itm.notes or ""),
                    "raw_text": safe_raw,
                    "sender": sender_number,
                }
                for itm in items
            ]
            payload = _with_webhook_secret({
                "action": "CREATE",
                "items": batch_items,
                "raw_text": safe_raw,
                "sender": sender_number,
            })
            try:
                async with httpx.AsyncClient(timeout=SHEETS_TIMEOUT, follow_redirects=True) as client:
                    resp = await client.post(settings.google_sheet_webhook_url, json=payload)
                    if resp.status_code in [200, 201]:
                        data = resp.json()
                        assigned_rows = data.get("rows")
                        if not assigned_rows:
                            first_row = data.get("row")
                            assigned_rows = [first_row + i for i in range(len(items))] if first_row else []
                        if assigned_rows:
                            logger.info(f"Berhasil batch append {len(assigned_rows)} transaksi ke Sheets: Baris {assigned_rows}")
                            return True, assigned_rows
                        if data.get("status") == "success":
                            return True, []
                    else:
                        logger.error(f"Gagal batch append: {resp.status_code} - {resp.text}")

            except httpx.TimeoutException as exc:
                logger.warning(f"Timeout saat append Webhook: {exc}. Memverifikasi data langsung ke Sheets...")
                try:
                    verify_data = await self.get_report(period="today")
                    if verify_data and verify_data.get("transactions"):
                        existing_items = verify_data.get("transactions", [])
                        matched_rows = []
                        total_count = verify_data.get("count", len(existing_items))
                        for i, itm in enumerate(items):
                            for ex in existing_items:
                                if ex.get("item", "").strip().lower() == itm.item.strip().lower() and ex.get("amount") == itm.amount:
                                    matched_rows.append(5 + total_count - len(items) + 1 + i)
                                    break
                        if matched_rows:
                            logger.info(f"Data transaksi terverifikasi telah masuk di Sheets pada baris {matched_rows}")
                            return True, matched_rows
                except Exception as verify_err:
                    logger.error(f"Gagal saat verifikasi data Sheets: {verify_err}")

            except Exception as exc:
                logger.error(f"Error saat append Webhook: {exc}")

        # 2. Alternatif Service Account (gspread via thread agar non-blocking)
        def _gspread_append() -> Tuple[bool, List[int]]:
            client = self._get_client()
            if not (client and settings.spreadsheet_id):
                return False, []
            try:
                spreadsheet = client.open_by_key(settings.spreadsheet_id)
                sheet = spreadsheet.worksheet(settings.spreadsheet_sheet_name)
                col_a = sheet.col_values(1)
                start_row = max(len(col_a) + 1, 6)

                rows_data = []
                assigned_rows = []
                for idx, itm in enumerate(items):
                    rows_data.append([
                        now_str,
                        itm.date,
                        sanitize_spreadsheet_cell(itm.item),
                        itm.category,
                        itm.amount,
                        sanitize_spreadsheet_cell(itm.notes or ""),
                        safe_raw,
                        sender_number
                    ])
                    assigned_rows.append(start_row + idx)

                end_row = start_row + len(rows_data) - 1
                sheet.update(range_name=f"A{start_row}:H{end_row}", values=rows_data)
                logger.info(f"Berhasil append {len(items)} transaksi via gspread: baris {assigned_rows}")
                return True, assigned_rows
            except Exception as exc:
                logger.error(f"Error append gspread: {exc}")
                return False, []

        return await asyncio.to_thread(_gspread_append)

    async def update_expense(
        self,
        target_row: int,
        item: ExpenseItem,
        raw_text: str,
        sender_number: str
    ) -> Tuple[bool, Optional[int]]:
        """Memperbarui 1 transaksi pada target_row (action: UPDATE)."""
        now_str = get_wib_now().strftime("%Y-%m-%d %H:%M:%S")
        safe_item = sanitize_spreadsheet_cell(item.item)
        safe_notes = sanitize_spreadsheet_cell(item.notes or "")
        safe_raw = sanitize_spreadsheet_cell(raw_text)

        if settings.google_sheet_webhook_url:
            try:
                payload = _with_webhook_secret({
                    "action": "UPDATE",
                    "target_row": target_row,
                    "timestamp": now_str,
                    "date": item.date,
                    "item": safe_item,
                    "category": item.category,
                    "amount": item.amount,
                    "notes": safe_notes,
                    "raw_text": safe_raw,
                    "sender": sender_number
                })
                async with httpx.AsyncClient(timeout=SHEETS_TIMEOUT, follow_redirects=True) as client:
                    resp = await client.post(settings.google_sheet_webhook_url, json=payload)
                    if resp.status_code in [200, 201]:
                        logger.info(f"Berhasil update transaksi via Webhook pada baris {target_row}: {item.item}")
                        return True, target_row
                    logger.error(f"Gagal update via Webhook: {resp.status_code} - {resp.text}")
            except Exception as exc:
                logger.error(f"Error saat update via Webhook: {exc}")

        def _gspread_update() -> Tuple[bool, Optional[int]]:
            client = self._get_client()
            if not (client and settings.spreadsheet_id):
                return False, None
            try:
                spreadsheet = client.open_by_key(settings.spreadsheet_id)
                sheet = spreadsheet.worksheet(settings.spreadsheet_sheet_name)
                row_data = [
                    now_str,
                    item.date,
                    item.item,
                    item.category,
                    item.amount,
                    item.notes or "",
                    raw_text,
                    sender_number
                ]
                sheet.update(range_name=f"A{target_row}:H{target_row}", values=[row_data])
                return True, target_row
            except Exception as exc:
                logger.error(f"Error update gspread: {exc}")
                return False, None

        return await asyncio.to_thread(_gspread_update)

    async def delete_expenses(
        self,
        target_rows: List[int],
        sender_number: str
    ) -> Tuple[bool, List[int]]:
        """Menghapus 1 atau lebih baris transaksi (action: DELETE)."""
        if not target_rows:
            return False, []

        if settings.google_sheet_webhook_url:
            try:
                payload = _with_webhook_secret({
                    "action": "DELETE",
                    "target_rows": target_rows,
                    "target_row": target_rows[0],
                    "sender": sender_number
                })
                async with httpx.AsyncClient(timeout=SHEETS_TIMEOUT, follow_redirects=True) as client:
                    resp = await client.post(settings.google_sheet_webhook_url, json=payload)
                    if resp.status_code in [200, 201]:
                        logger.info(f"Berhasil delete baris {target_rows} via Webhook")
                        return True, target_rows
                    logger.error(f"Gagal delete via Webhook: {resp.status_code} - {resp.text}")
            except Exception as exc:
                logger.error(f"Error delete via Webhook: {exc}")

        def _gspread_delete() -> Tuple[bool, List[int]]:
            client = self._get_client()
            if not (client and settings.spreadsheet_id):
                return False, []
            try:
                spreadsheet = client.open_by_key(settings.spreadsheet_id)
                sheet = spreadsheet.worksheet(settings.spreadsheet_sheet_name)
                deleted = []
                for t_row in sorted(target_rows, reverse=True):
                    col_a = sheet.col_values(1)
                    last_row = len(col_a)
                    if t_row <= last_row:
                        if t_row < last_row:
                            vals = sheet.get_values(f"A{t_row+1}:H{last_row}")
                            sheet.update(range_name=f"A{t_row}:H{last_row-1}", values=vals)
                        sheet.batch_clear([f"A{last_row}:H{last_row}"])
                        deleted.append(t_row)
                return True, deleted
            except Exception as exc:
                logger.error(f"Error delete gspread: {exc}")
                return False, []

        return await asyncio.to_thread(_gspread_delete)

    async def get_report(
        self,
        period: str = "today",
        target_date: Optional[str] = None,
        category: Optional[str] = None,
        target_month: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Mengambil data rekap/laporan harian atau bulanan dari Google Sheets."""
        if settings.google_sheet_webhook_url:
            try:
                payload = _with_webhook_secret({
                    "action": "REPORT",
                    "period": period,
                    "target_date": target_date,
                    "target_month": target_month,
                    "category": category
                })
                async with httpx.AsyncClient(timeout=SHEETS_TIMEOUT, follow_redirects=True) as client:
                    resp = await client.post(settings.google_sheet_webhook_url, json=payload)
                    if resp.status_code in [200, 201]:
                        data = resp.json()
                        if data.get("status") == "success":
                            return data
                    logger.warning(f"Gagal get_report via Webhook: {resp.status_code} - {resp.text}")
            except Exception as exc:
                logger.error(f"Error saat memanggil get_report Webhook: {exc}")

        return None

    async def record_income(
        self,
        amount: int,
        item: str = "Gaji",
        date: Optional[str] = None,
        raw_text: str = "",
        sender_number: str = "",
        mode: str = "set"
    ) -> Tuple[bool, Optional[Dict[str, Any]]]:
        """Mencatat pemasukan aktual bulanan ke sheet Anggaran (action: INCOME)."""
        now_wib = get_wib_now()
        now_str = now_wib.strftime("%Y-%m-%d %H:%M:%S")

        if settings.google_sheet_webhook_url:
            try:
                payload = _with_webhook_secret({
                    "action": "INCOME",
                    "amount": amount,
                    "item": sanitize_spreadsheet_cell(item),
                    "date": date or now_wib.strftime("%Y-%m-%d"),
                    "mode": mode,
                    "raw_text": sanitize_spreadsheet_cell(raw_text),
                    "sender": sender_number,
                    "timestamp": now_str
                })
                async with httpx.AsyncClient(timeout=SHEETS_TIMEOUT, follow_redirects=True) as client:
                    resp = await client.post(settings.google_sheet_webhook_url, json=payload)
                    if resp.status_code in [200, 201]:
                        data = resp.json()
                        if data.get("status") == "success":
                            logger.info(f"Berhasil record_income via Webhook: {item} - {amount}")
                            return True, data
                    logger.warning(f"Gagal record_income Webhook: {resp.status_code} - {resp.text}")
            except Exception as exc:
                logger.error(f"Error saat record_income Webhook: {exc}")

        return False, {
            "status": "pending_deployment",
            "month": "Bulan Ini",
            "amount": amount,
            "total_expense": None,
            "surplus": None,
            "target_tabungan": getattr(settings, "default_savings_target", 3_000_000)
        }

    async def search_history(
        self,
        query: Optional[str] = None,
        target_date: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 50
    ) -> Optional[Dict[str, Any]]:
        """
        Mencari histori/breakdown transaksi dari Google Sheets berdasarkan rentang tanggal, kategori, atau kata kunci (action: SEARCH).
        """
        if settings.google_sheet_webhook_url:
            try:
                fetch_limit = max(limit, 500) if query else limit
                payload = _with_webhook_secret({
                    "action": "SEARCH",
                    "query": query or "",
                    "target_date": target_date,
                    "start_date": start_date,
                    "end_date": end_date,
                    "category": category,
                    "limit": fetch_limit
                })
                async with httpx.AsyncClient(timeout=SHEETS_TIMEOUT, follow_redirects=True) as client:
                    resp = await client.post(settings.google_sheet_webhook_url, json=payload)
                    if resp.status_code in [200, 201]:
                        data = resp.json()
                        if data.get("status") == "success":
                            if query:
                                all_txs = filter_transactions_by_query(
                                    data.get("transactions", []),
                                    query
                                )
                                data["total_count"] = len(all_txs)
                                data["total_amount"] = sum(int(t.get("amount") or 0) for t in all_txs)
                                data["transactions"] = all_txs[:limit]
                                data["count"] = len(data["transactions"])
                            logger.info(
                                f"Berhasil search_history: cat='{category}' range={start_date}..{end_date} "
                                f"query='{query}' -> {data.get('count', 0)}/{data.get('total_count', data.get('count', 0))} transaksi"
                            )
                            return data
                    logger.warning(f"Gagal search_history Webhook: {resp.status_code} - {resp.text}")
            except Exception as exc:
                logger.error(f"Error saat search_history Webhook: {exc}")

        return None


sheets_service = GoogleSheetsService()
