import logging
from collections import OrderedDict
from datetime import timedelta
from typing import Optional, Tuple, Dict, Any
from fastapi import FastAPI, Header, HTTPException, status
from pydantic import BaseModel

from app.config import settings
from app.models import ParsedExpense, ExpenseItem, ExpenseAction
from app.utils import get_wib_now
from app.security import (
    is_sender_allowed,
    verify_secret,
    sanitize_user_text,
    rate_limiter,
)
from app.services.parser import parse_expense_message, answer_history_query
from app.services.sheets import sheets_service
from app.services.memory import transaction_memory
from app.services.whatsapp import (
    format_create_confirmation,
    format_update_confirmation,
    format_delete_confirmation,
    format_clarification_message,
    format_daily_report,
    format_monthly_report,
    format_income_confirmation,
    format_query_breakdown,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("catatan-pengeluaran")

app = FastAPI(
    title="Catatan Uang WhatsApp Bot",
    description="Backend API untuk mencatat pengeluaran via WhatsApp Gateway, LLM, dan Google Sheets",
    version="2.8.0"
)

PROCESSED_MESSAGE_IDS = OrderedDict()
MAX_CACHE_SIZE = 500


def is_message_already_processed(message_id: str) -> bool:
    if not message_id:
        return False
    if message_id in PROCESSED_MESSAGE_IDS:
        return True
    PROCESSED_MESSAGE_IDS[message_id] = True
    if len(PROCESSED_MESSAGE_IDS) > MAX_CACHE_SIZE:
        PROCESSED_MESSAGE_IDS.popitem(last=False)
    return False


def _save_turn(
    from_number: str,
    user_text: str,
    reply: str,
    meta: Optional[Dict[str, Any]] = None
):
    """Menyimpan ringkasan giliran chat untuk konteks follow-up (TTL 15 menit)."""
    first_line = reply.splitlines()[0] if reply else ""
    transaction_memory.add_chat_turn(
        sender=from_number,
        user_text=user_text,
        bot_summary=first_line,
        meta=meta
    )


async def handle_chat_action(
    text: str,
    from_number: str
) -> Tuple[str, ParsedExpense]:
    """
    Memproses teks pengguna dan mengeksekusi aksi transaksi:
    CREATE (single/multi), UPDATE, DELETE, REPORT, INCOME, QUERY (histori/breakdown), CLARIFY.
    """
    # 1. Konteks riwayat transaksi & percakapan jangka pendek
    recent_txs = transaction_memory.get_recent_transactions(from_number, limit=10)
    recent_chat = transaction_memory.get_recent_chat_turns(from_number, limit=4)

    # 2. Parsing dengan Gemini sadar konteks
    parsed: ParsedExpense = await parse_expense_message(
        text,
        recent_transactions=recent_txs,
        recent_chat_turns=recent_chat
    )

    # 3. Tangani kasus tidak valid / klarifikasi
    if not parsed.is_valid or parsed.action == ExpenseAction.CLARIFY:
        reply = format_clarification_message(parsed.clarification_needed)
        _save_turn(from_number, text, reply, {"action": "CLARIFY"})
        return reply, parsed

    # 4. Aksi CREATE (Tambah Baru - Single atau Multi-Transaksi Batch)
    if parsed.action == ExpenseAction.CREATE:
        if not parsed.items:
            reply = format_clarification_message(parsed.clarification_needed)
            _save_turn(from_number, text, reply, {"action": "CLARIFY"})
            return reply, parsed

        saved, assigned_rows = await sheets_service.append_expenses(
            items=parsed.items,
            raw_text=text,
            sender_number=from_number
        )
        if saved and assigned_rows:
            for idx, itm in enumerate(parsed.items):
                row_idx = assigned_rows[idx] if idx < len(assigned_rows) else None
                transaction_memory.add_transaction(from_number, {
                    "row": row_idx,
                    "item": itm.item,
                    "amount": itm.amount,
                    "category": itm.category,
                    "date": itm.date,
                    "notes": itm.notes or "",
                    "raw_text": text
                })

        reply = format_create_confirmation(
            items=parsed.items,
            saved_to_sheets=saved,
            assigned_rows=assigned_rows
        )
        _save_turn(from_number, text, reply, {"action": "CREATE"})
        return reply, parsed

    # 5. Aksi UPDATE (Revisi / Koreksi)
    elif parsed.action == ExpenseAction.UPDATE:
        if not parsed.items:
            reply = format_clarification_message("Tidak ada data revisi yang terdeteksi.")
            return reply, parsed

        item_to_update = parsed.items[0]
        is_generic_last = any(k in text.lower() for k in ["tadi", "barusan", "terakhir", "salah", "ralat", "harusnya"])
        has_specific_item = False
        if item_to_update.item and item_to_update.item.lower() not in ["transaksi", "pengeluaran", "item", "pencatatan"]:
            has_specific_item = item_to_update.item.lower() in text.lower()

        target_row = item_to_update.target_row
        if (not target_row) or (is_generic_last and not has_specific_item):
            last_tx = transaction_memory.get_last_transaction(from_number)
            if last_tx:
                target_row = last_tx.get("row")
                if not item_to_update.item or item_to_update.item.lower() in ["transaksi", "pengeluaran", "item"]:
                    item_to_update.item = last_tx.get("item", "")

        if not target_row:
            reply = format_clarification_message(
                "Tidak ditemukan riwayat transaksi sebelumnya yang bisa direvisi."
            )
            return reply, parsed

        old_tx = transaction_memory.get_transaction_by_row(from_number, target_row)
        saved, _ = await sheets_service.update_expense(
            target_row=target_row,
            item=item_to_update,
            raw_text=text,
            sender_number=from_number
        )
        if saved:
            transaction_memory.update_transaction(from_number, target_row, {
                "item": item_to_update.item,
                "amount": item_to_update.amount,
                "category": item_to_update.category,
                "date": item_to_update.date,
                "notes": item_to_update.notes or "",
                "raw_text": text
            })

        reply = format_update_confirmation(
            item=item_to_update,
            saved_to_sheets=saved,
            target_row=target_row,
            old_tx=old_tx
        )
        _save_turn(from_number, text, reply, {"action": "UPDATE"})
        return reply, parsed

    # 6. Aksi DELETE (Batal / Hapus)
    elif parsed.action == ExpenseAction.DELETE:
        is_generic_last = any(k in text.lower() for k in ["terakhir", "barusan", "tadi", "cancel", "batal"])
        has_specific_item = False
        if parsed.items and len(parsed.items) == 1:
            itm_name = parsed.items[0].item.strip().lower()
            if itm_name and itm_name not in ["transaksi", "pengeluaran", "item", "pencatatan"]:
                has_specific_item = itm_name in text.lower()

        if (not parsed.items) or (is_generic_last and not has_specific_item):
            last_tx = transaction_memory.get_last_transaction(from_number)
            if last_tx:
                parsed.items = [ExpenseItem(
                    item=last_tx.get("item", ""),
                    amount=last_tx.get("amount", 0),
                    category=last_tx.get("category", "Lain-lain"),
                    date=last_tx.get("date", ""),
                    target_row=last_tx.get("row")
                )]

        target_rows = [itm.target_row for itm in parsed.items if itm.target_row]
        if not target_rows:
            reply = format_clarification_message(
                "Tidak ditemukan transaksi sebelumnya yang bisa dibatalkan atau dihapus."
            )
            return reply, parsed

        saved, deleted_rows = await sheets_service.delete_expenses(
            target_rows=target_rows,
            sender_number=from_number
        )
        if saved:
            for r in target_rows:
                transaction_memory.delete_transaction(from_number, r)

        reply = format_delete_confirmation(
            items=parsed.items,
            saved_to_sheets=saved,
            deleted_rows=deleted_rows
        )
        _save_turn(from_number, text, reply, {"action": "DELETE"})
        return reply, parsed

    # 7. Aksi REPORT (Laporan Harian / Bulanan / Sisa Anggaran)
    elif parsed.action == ExpenseAction.REPORT:
        period = parsed.report_period or "today"
        now_wib = get_wib_now()
        target_date = now_wib.strftime("%Y-%m-%d")
        if period == "yesterday":
            target_date = (now_wib - timedelta(days=1)).strftime("%Y-%m-%d")

        report_data = await sheets_service.get_report(
            period=period,
            target_date=target_date,
            category=parsed.report_category
        )

        meta: Dict[str, Any] = {
            "action": "REPORT",
            "category": parsed.report_category,
        }
        if period == "this_month":
            meta["start_date"] = now_wib.strftime("%Y-%m-01")
            meta["end_date"] = now_wib.strftime("%Y-%m-%d")
        else:
            meta["start_date"] = target_date
            meta["end_date"] = target_date

        if report_data and report_data.get("status") == "success":
            if report_data.get("report_type") == "monthly":
                reply = format_monthly_report(report_data)
                _save_turn(from_number, text, reply, meta)
                return reply, parsed
            elif report_data.get("report_type") == "daily":
                reply = format_daily_report(report_data)
                _save_turn(from_number, text, reply, meta)
                return reply, parsed

        # Fallback lokal jika Webhook belum terhubung atau error
        user_txs = transaction_memory.get_recent_transactions(from_number, limit=50)
        day_txs = [t for t in user_txs if t.get("date") == target_date]
        if parsed.report_category:
            day_txs = [t for t in day_txs if t.get("category", "").lower() == parsed.report_category.lower()]

        total_amt = sum(t.get("amount", 0) for t in day_txs)
        cat_map = {}
        for t in day_txs:
            c = t.get("category", "Lain-lain")
            cat_map[c] = cat_map.get(c, 0) + t.get("amount", 0)

        fallback_report = {
            "query_date": target_date,
            "total_amount": total_amt,
            "count": len(day_txs),
            "categories": cat_map,
            "transactions": day_txs
        }
        reply = format_daily_report(fallback_report)
        _save_turn(from_number, text, reply, meta)
        return reply, parsed

    # 8. Aksi INCOME (Pencatatan Pemasukan / Gaji Bulanan)
    elif parsed.action == ExpenseAction.INCOME:
        if not parsed.items:
            reply = format_clarification_message(
                "Nominal pemasukan belum terbaca. Contoh pengisian: 'gaji masuk 5jt' atau 'pemasukan 5 juta'."
            )
            return reply, parsed

        income_item = parsed.items[0]
        is_add = any(k in text.lower() for k in ["tambah", "bonus", "ekstra", "tambahan"])
        mode = "add" if is_add else "set"

        saved, inc_data = await sheets_service.record_income(
            amount=income_item.amount,
            item=income_item.item or "Gaji",
            date=income_item.date,
            raw_text=text,
            sender_number=from_number,
            mode=mode
        )

        reply = format_income_confirmation(
            item_name=income_item.item or "Pemasukan",
            amount=income_item.amount,
            income_data=inc_data,
            saved_to_sheets=saved
        )
        _save_turn(from_number, text, reply, {"action": "INCOME"})
        return reply, parsed

    # 9. Aksi QUERY (Tanya Histori / Breakdown Daftar Transaksi)
    elif parsed.action == ExpenseAction.QUERY:
        start_date = parsed.query_start_date or parsed.query_date
        end_date = parsed.query_end_date or parsed.query_date

        search_res = await sheets_service.search_history(
            query=parsed.query_keyword,
            target_date=parsed.query_date,
            start_date=start_date,
            end_date=end_date,
            category=parsed.report_category,
            limit=50
        )

        txs = []
        tot_amt = 0
        tot_cnt = 0
        source_note = "Data sinkron dengan Google Sheets"

        if search_res and search_res.get("status") == "success":
            txs = search_res.get("transactions", [])
            tot_amt = search_res.get("total_amount", sum(t.get("amount", 0) for t in txs))
            tot_cnt = search_res.get("total_count", len(txs))
        else:
            # Fallback ke memori lokal jika Google Sheets webhook gagal
            source_note = "Data dari memori lokal (Google Sheets tidak merespons)"
            all_mem = transaction_memory.get_recent_transactions(from_number, limit=20)
            filtered = []
            for t in all_mem:
                tx_d = t.get("date", "")
                if start_date and (not tx_d or tx_d < start_date):
                    continue
                if end_date and (not tx_d or tx_d > end_date):
                    continue
                if parsed.report_category and parsed.report_category.lower() not in t.get("category", "").lower():
                    continue
                if parsed.query_keyword:
                    kw = parsed.query_keyword.lower()
                    combined = " ".join([
                        t.get("item", ""),
                        t.get("category", ""),
                        t.get("raw_text", ""),
                        t.get("notes", "")
                    ]).lower()
                    if kw not in combined:
                        continue
                filtered.append(t)
            txs = filtered
            tot_amt = sum(t.get("amount", 0) for t in txs)
            tot_cnt = len(txs)

        if parsed.query_wants_breakdown:
            reply = format_query_breakdown(
                transactions=txs,
                total_amount=tot_amt,
                total_count=tot_cnt,
                category=parsed.report_category,
                keyword=parsed.query_keyword,
                start_date=start_date,
                end_date=end_date,
                source_note=source_note
            )
        else:
            reply = await answer_history_query(
                user_query=text,
                transactions=txs,
                total_amount=tot_amt,
                total_count=tot_cnt,
                keyword=parsed.query_keyword or parsed.report_category,
                target_date=parsed.query_date or start_date
            )

        _save_turn(from_number, text, reply, {
            "action": "QUERY",
            "category": parsed.report_category,
            "start_date": start_date,
            "end_date": end_date,
        })
        return reply, parsed

    reply = format_clarification_message(parsed.clarification_needed)
    return reply, parsed


@app.get("/")
async def root():
    return {
        "status": "online",
        "service": "Catatan Uang WhatsApp Bot v2.8",
        "features": ["MULTI_TRANSACTION", "CREATE", "UPDATE", "DELETE", "REPORT", "INCOME", "QUERY", "BREAKDOWN", "CLARIFY"],
        "docs": "/docs"
    }


class BotMessageRequest(BaseModel):
    message_id: Optional[str] = None
    from_number: str
    text: str


@app.post("/api/bot-message")
async def bot_message_endpoint(
    payload: BotMessageRequest,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key")
):
    """Endpoint pemrosesan pesan dari WhatsApp Gateway (Baileys)."""
    if settings.internal_api_key and not verify_secret(x_api_key or "", settings.internal_api_key):
        logger.warning("Permintaan /api/bot-message ditolak: X-API-Key tidak valid.")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")

    if not is_sender_allowed(payload.from_number, settings.allowed_numbers):
        logger.warning(f"Pesan dari nomor tidak terdaftar ({payload.from_number}) diabaikan.")
        return {"status": "ignored", "reason": "unauthorized_sender"}

    msg_id = payload.message_id
    if msg_id and is_message_already_processed(msg_id):
        logger.info(f"Pesan ID {msg_id} sudah pernah diproses. Lewati.")
        return {"status": "skipped", "reason": "duplicate"}

    if not rate_limiter.is_allowed(payload.from_number, settings.rate_limit_per_minute):
        logger.warning(f"Rate limit tercapai untuk {payload.from_number}.")
        return {
            "status": "rate_limited",
            "reply": "Terlalu banyak pesan dalam waktu singkat. Mohon tunggu sebentar sebelum mengirim pesan lagi."
        }

    clean_text = sanitize_user_text(payload.text, max_length=settings.max_message_length)
    if not clean_text:
        return {"status": "ignored", "reason": "empty_message"}

    logger.info(f"Menerima chat dari {payload.from_number}:\n'{clean_text}'")

    reply_text, parsed = await handle_chat_action(
        text=clean_text,
        from_number=payload.from_number
    )

    return {
        "status": "success",
        "reply": reply_text,
        "parsed": parsed.model_dump()
    }


class TestExpenseRequest(BaseModel):
    message: str
    from_number: Optional[str] = "test_user"


@app.post("/api/test-expense")
async def test_expense_endpoint(
    payload: TestExpenseRequest,
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key")
):
    if not settings.enable_test_endpoint:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Endpoint tidak aktif.")

    if settings.internal_api_key and not verify_secret(x_api_key or "", settings.internal_api_key):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")

    clean_text = sanitize_user_text(payload.message, max_length=settings.max_message_length)
    reply_text, parsed = await handle_chat_action(
        text=clean_text,
        from_number=payload.from_number or "test_user"
    )

    return {
        "raw_message": clean_text,
        "parsed": parsed.model_dump(),
        "preview_reply": reply_text
    }
