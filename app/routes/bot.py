import logging
from collections import OrderedDict
from typing import Optional

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel

from app.core.config import settings
from app.core.security import (
    is_sender_allowed,
    rate_limiter,
    sanitize_user_text,
    verify_secret,
)
from app.services.chat import handle_chat_action

router = APIRouter()
logger = logging.getLogger("catatan-pengeluaran")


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


@router.get("/")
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


@router.post("/api/bot-message")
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


@router.post("/api/test-expense")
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
