import logging
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import settings
from app.core.utils import format_rupiah, strip_emojis
from app.models import ExpenseItem

logger = logging.getLogger(__name__)

GRAPH_API_URL = "https://graph.facebook.com/v22.0"


def format_create_confirmation(
    items: List[ExpenseItem],
    saved_to_sheets: bool,
    assigned_rows: Optional[List[int]] = None
) -> str:
    """Memformat balasan konfirmasi penambahan transaksi (tanpa emotikon)."""
    if not items:
        return "Tidak ada data transaksi yang berhasil diproses."

    status_footer = "Tersimpan di Google Sheets" if saved_to_sheets else "Gagal tersimpan ke Google Sheets"

    if len(items) == 1:
        itm = items[0]
        row_str = f"Baris {assigned_rows[0]}" if (assigned_rows and len(assigned_rows) > 0) else "Google Sheets"
        lines = [
            "*Pengeluaran Dicatat*",
            f"- Item: {itm.item}",
            f"- Nominal: {format_rupiah(itm.amount)}",
            f"- Kategori: {itm.category}",
            f"- Tanggal: {itm.date}",
        ]
        if itm.notes:
            lines.append(f"- Catatan: {itm.notes}")
        lines.append("")
        lines.append(f"_{'Tersimpan di ' + row_str if saved_to_sheets else 'Gagal simpan ke Sheets'}_")
        return "\n".join(lines)

    total_amount = sum(itm.amount for itm in items)
    lines = [
        f"*{len(items)} Pengeluaran Dicatat*",
        ""
    ]

    for idx, itm in enumerate(items, start=1):
        row_info = f" (Baris {assigned_rows[idx-1]})" if (assigned_rows and len(assigned_rows) >= idx) else ""
        lines.append(f"{idx}. *{itm.item}*{row_info}")
        lines.append(f"   - Nominal: {format_rupiah(itm.amount)}")
        lines.append(f"   - Kategori: {itm.category}")
        lines.append(f"   - Tanggal: {itm.date}")
        if itm.notes:
            lines.append(f"   - Catatan: {itm.notes}")
        lines.append("")

    lines.append(f"*Total*: *{format_rupiah(total_amount)}*")
    lines.append(f"_{status_footer}_")
    return "\n".join(lines)


def format_update_confirmation(
    item: ExpenseItem,
    saved_to_sheets: bool,
    target_row: Optional[int] = None,
    old_tx: Optional[Dict[str, Any]] = None
) -> str:
    """Memformat balasan revisi transaksi (tanpa emotikon)."""
    row_text = f"Baris {target_row}" if target_row else "Google Sheets"
    status_sheet = f"Terupdate di {row_text}" if saved_to_sheets else "Gagal update di Sheets"

    if old_tx and old_tx.get("item") and old_tx.get("item") != item.item:
        item_display = f"{old_tx.get('item')} -> {item.item}"
    else:
        item_display = item.item

    if old_tx and old_tx.get("amount") and old_tx.get("amount") != item.amount:
        amount_display = f"{format_rupiah(old_tx.get('amount'))} -> {format_rupiah(item.amount)}"
    else:
        amount_display = format_rupiah(item.amount)

    if old_tx and old_tx.get("category") and old_tx.get("category") != item.category:
        cat_display = f"{old_tx.get('category')} -> {item.category}"
    else:
        cat_display = item.category

    lines = [
        "*Pengeluaran Diperbarui*",
        f"- Item: {item_display}",
        f"- Nominal: {amount_display}",
        f"- Kategori: {cat_display}",
        f"- Tanggal: {item.date}",
    ]
    if item.notes:
        lines.append(f"- Catatan: {item.notes}")
    lines.append("")
    lines.append(f"_{status_sheet}_")
    return "\n".join(lines)


def format_delete_confirmation(
    items: List[ExpenseItem],
    saved_to_sheets: bool,
    deleted_rows: Optional[List[int]] = None
) -> str:
    """Memformat balasan hapus / pembatalan transaksi (tanpa emotikon)."""
    if not items:
        return "Tidak ada data transaksi yang dihapus."

    if len(items) == 1:
        itm = items[0]
        row_str = f"Baris {deleted_rows[0]}" if (deleted_rows and len(deleted_rows) > 0) else "Google Sheets"
        lines = [
            "*Pengeluaran Dihapus*",
            f"- Item: {itm.item}",
            f"- Nominal: {format_rupiah(itm.amount)}",
            f"- Kategori: {itm.category}",
            f"- Tanggal: {itm.date}",
            "",
            f"_{'Dihapus dari ' + row_str if saved_to_sheets else 'Gagal hapus di Sheets'}_"
        ]
        return "\n".join(lines)

    lines = [
        f"*{len(items)} Pengeluaran Dihapus*",
        ""
    ]
    for idx, itm in enumerate(items, start=1):
        lines.append(f"{idx}. {itm.item} ({format_rupiah(itm.amount)})")
    lines.append("")
    lines.append(f"_{'Dihapus dari Google Sheets' if saved_to_sheets else 'Gagal hapus di Sheets'}_")
    return "\n".join(lines)


def format_clarification_message(clarification: Optional[str]) -> str:
    """Membuat teks balasan informasi atau klarifikasi yang ramah (tanpa emotikon)."""
    msg = clarification or "Format pesan belum terbaca. Silakan kirimkan dengan format sederhana seperti 'kopi 18rb' atau 'bensin 38k, warteg 20k'."
    msg_cleaned = strip_emojis(msg)

    if any(k in msg_cleaned.lower() for k in ["transaksi terakhir", "catatan terakhir", "riwayat", "kamu baru mencatat"]):
        return f"*Riwayat Transaksi*\n\n{msg_cleaned}"
    elif any(k in msg_cleaned.lower() for k in ["halo", "selamat", "hai", "bisa bantu"]):
        return f"*Halo!*\n\n{msg_cleaned}"

    return f"*Perlu Klarifikasi*\n\n{msg_cleaned}"


def format_daily_report(report_data: Dict[str, Any]) -> str:
    """Memformat laporan pengeluaran harian (tanpa emotikon)."""
    q_date = report_data.get("query_date", "")
    total = report_data.get("total_amount", 0)
    count = report_data.get("count", 0)
    categories = report_data.get("categories", {})
    transactions = report_data.get("transactions", [])

    lines = [
        f"*Rekap Pengeluaran ({q_date})*",
        ""
    ]

    if count == 0 or total == 0:
        lines.append("Belum ada transaksi pengeluaran yang tercatat untuk tanggal ini.")
        lines.append("")
        lines.append("_Data sinkron dengan Google Sheets_")
        return "\n".join(lines)

    lines.append(f"Total Pengeluaran: {format_rupiah(total)} ({count} transaksi)")
    lines.append("")

    if categories:
        lines.append("Rincian per Kategori:")
        for cat, amt in categories.items():
            lines.append(f"- {cat}: {format_rupiah(amt)}")
        lines.append("")

    if transactions:
        lines.append("Daftar Transaksi:")
        for idx, tx in enumerate(transactions, start=1):
            lines.append(f"{idx}. {tx.get('item')}: {format_rupiah(tx.get('amount', 0))} ({tx.get('category', '')})")
        lines.append("")

    lines.append("_Data sinkron dengan Google Sheets_")
    return "\n".join(lines)


def format_income_confirmation(
    item_name: str,
    amount: int,
    income_data: Optional[Dict[str, Any]] = None,
    saved_to_sheets: bool = True
) -> str:
    """Memformat balasan konfirmasi pencatatan pemasukan bulanan (tanpa emotikon)."""
    month_name = income_data.get("month", "Bulan Ini") if income_data else "Bulan Ini"
    lines = [
        "*Pemasukan Dicatat*",
        f"- Sumber: {item_name}",
        f"- Nominal: {format_rupiah(amount)}",
        f"- Periode: {month_name}",
    ]

    if income_data and income_data.get("status") == "success":
        total_exp = income_data.get("total_expense")
        surplus = income_data.get("surplus")
        tabungan = income_data.get("target_tabungan")
        tab_diff = income_data.get("tabungan_diff")

        lines.append("")
        lines.append("Ringkasan Keuangan:")
        if total_exp is not None:
            lines.append(f"- Belanja Aktual: {format_rupiah(total_exp)}")
        if surplus is not None:
            lines.append(f"- Surplus Bulan Ini: {format_rupiah(surplus)}")
        if tabungan is not None:
            lines.append(f"- Target Tabungan: {format_rupiah(tabungan)}")
            if tab_diff is not None:
                if tab_diff >= 0:
                    lines.append(f"- Posisi Tabungan: Surplus aman di atas target (+{format_rupiah(tab_diff)})")
                else:
                    lines.append(f"- Posisi Tabungan: Di bawah target tabungan ({format_rupiah(tab_diff)})")

    lines.append("")
    if saved_to_sheets:
        lines.append("_Tersimpan di Sheet Anggaran_")
    else:
        lines.append("_Pemasukan tercatat (Perbarui Apps Script untuk sinkronisasi ke Sheet Anggaran)_")

    return "\n".join(lines)


def format_monthly_report(report_data: Dict[str, Any]) -> str:
    """Memformat laporan anggaran bulanan (tanpa emotikon)."""
    m_name = report_data.get("month_name", "Bulan Ini")
    total_budget = report_data.get("total_budget", 0)
    total_actual = report_data.get("total_actual", 0)
    total_remaining = report_data.get("total_remaining", 0)
    total_percent = report_data.get("total_percent", 0)
    eval_text = report_data.get("evaluation", "")
    categories = report_data.get("categories", [])
    transactions = report_data.get("transactions", [])
    actual_income = report_data.get("actual_income")
    surplus = report_data.get("surplus")
    target_tabungan = report_data.get("target_tabungan")

    lines = [
        f"*Laporan Anggaran ({m_name})*",
        "",
        f"Total Anggaran: {format_rupiah(total_budget)}",
        f"Total Aktual: {format_rupiah(total_actual)} ({total_percent}%)",
        f"Sisa Anggaran: {format_rupiah(total_remaining)}",
    ]

    if actual_income and actual_income > 0:
        lines.append(f"Pemasukan Aktual: {format_rupiah(actual_income)}")
        if surplus is not None:
            lines.append(f"Surplus Keuangan: {format_rupiah(surplus)}")
        if target_tabungan:
            lines.append(f"Target Tabungan: {format_rupiah(target_tabungan)}")

    lines.append("")

    if categories:
        lines.append("Rincian per Kategori:")
        for c in categories:
            c_name = c.get("category", "")
            c_act = c.get("actual", 0)
            c_bud = c.get("budget", 0)
            c_pct = c.get("percent", 0)
            c_rem = c.get("remaining", 0)
            lines.append(f"- {c_name}: {format_rupiah(c_act)} / {format_rupiah(c_bud)} ({c_pct}%) | Sisa: {format_rupiah(c_rem)}")
        lines.append("")

    if transactions:
        lines.append(f"Daftar Transaksi ({len(transactions)} item):")
        for idx, tx in enumerate(transactions, start=1):
            lines.append(f"{idx}. {tx.get('date', '-')} | {tx.get('item', '-')} - {format_rupiah(tx.get('amount', 0))}")
        lines.append("")

    if eval_text:
        lines.append(f"Status: {eval_text}")
        lines.append("")

    lines.append("_Data sinkron dengan Google Sheets_")
    return "\n".join(lines)


def format_query_breakdown(
    transactions: List[Dict[str, Any]],
    total_amount: int,
    total_count: int,
    category: Optional[str] = None,
    keyword: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    source_note: str = "Data sinkron dengan Google Sheets"
) -> str:
    """
    Memformat breakdown / daftar rincian transaksi secara deterministik (100% akurat, tanpa emotikon).
    """
    title_parts = []
    if category:
        title_parts.append(category)
    elif keyword:
        title_parts.append(f'"{keyword}"')
    else:
        title_parts.append("Semua Kategori")

    if start_date and end_date:
        period_str = start_date if start_date == end_date else f"{start_date} s/d {end_date}"
    elif start_date:
        period_str = f"mulai {start_date}"
    elif end_date:
        period_str = f"hingga {end_date}"
    else:
        period_str = "Semua Periode"

    lines = [
        f"*Breakdown Transaksi - {' '.join(title_parts)}*",
        f"Periode: {period_str}",
        ""
    ]

    if not transactions:
        lines.append("Tidak ditemukan transaksi yang sesuai dengan kriteria tersebut.")
        lines.append("")
        lines.append(f"_{source_note}_")
        return "\n".join(lines)

    lines.append(f"Total: *{format_rupiah(total_amount)}* ({total_count} transaksi)")
    lines.append("")
    lines.append("Rincian Item:")
    for idx, tx in enumerate(transactions, start=1):
        d = tx.get("date", "-")
        item = tx.get("item", "-")
        amt = format_rupiah(tx.get("amount", 0))
        cat_suffix = "" if category else f" ({tx.get('category', '-')})"
        note_suffix = f" [{tx.get('notes')}]" if tx.get("notes") else ""
        lines.append(f"{idx}. {d} | {item}: {amt}{cat_suffix}{note_suffix}")

    if total_count > len(transactions):
        lines.append("")
        lines.append(f"_Menampilkan {len(transactions)} transaksi terbaru dari total {total_count} transaksi._")

    lines.append("")
    lines.append(f"_{source_note}_")
    return "\n".join(lines)


async def send_whatsapp_message(to_number: str, message: str) -> bool:
    """Kirim balasan WA via Meta Cloud API jika token dikonfigurasi."""
    if not settings.whatsapp_token or not settings.whatsapp_phone_number_id:
        return False

    url = f"{GRAPH_API_URL}/{settings.whatsapp_phone_number_id}/messages"
    headers = {
        "Authorization": f"Bearer {settings.whatsapp_token}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": to_number,
        "type": "text",
        "text": {
            "preview_url": False,
            "body": message
        }
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(url, headers=headers, json=payload)
            return response.status_code in [200, 201]
    except Exception as exc:
        logger.error(f"Exception saat kirim pesan WhatsApp: {exc}")
        return False
