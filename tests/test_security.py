from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.security import (
    RateLimiter,
    is_sender_allowed,
    rate_limiter,
    sanitize_spreadsheet_cell,
    sanitize_user_text,
    validate_and_sanitize_parsed,
    verify_secret,
)
from app.core.utils import CATEGORIES
from app.main import app
from app.models import ExpenseAction, ExpenseItem, ParsedExpense

client = TestClient(app)


def test_formula_injection_sanitization():
    assert sanitize_spreadsheet_cell('=IMPORTDATA("https://evil.test")').startswith("'")
    assert sanitize_spreadsheet_cell("+cmd|' /C calc'!A0").startswith("'")
    assert sanitize_spreadsheet_cell("-1+1").startswith("'")
    assert sanitize_spreadsheet_cell("@SUM(A1:A10)").startswith("'")
    assert sanitize_spreadsheet_cell("  =HYPERLINK(\"x\")").startswith("'")
    assert sanitize_spreadsheet_cell("Kopi Susu 20rb") == "Kopi Susu 20rb"


def test_user_text_sanitization_and_length_cap():
    raw = "kopi\x00\x07 susu " + ("a" * 1500)
    clean = sanitize_user_text(raw, max_length=1000)
    assert "\x00" not in clean
    assert "\x07" not in clean
    assert len(clean) == 1000


def test_llm_output_defense_in_depth():
    malicious = ParsedExpense(
        action=ExpenseAction.CREATE,
        is_valid=True,
        items=[
            ExpenseItem(
                item="=IMPORTXML(\"http://evil\",\"//a\")",
                amount=25000,
                category="Kategori Palsu Hack",
                date="not-a-date",
                notes="+EVIL_FORMULA",
                target_row=2,  # header row!
            ),
            ExpenseItem(
                item="Negatif",
                amount=-50000,
                category="Makanan & Minuman",
                date="2026-12-01",
            ),
            ExpenseItem(
                item="Absurd Triliun",
                amount=99_000_000_000,
                category="Makanan & Minuman",
                date="2026-12-01",
            ),
        ],
    )
    sanitized = validate_and_sanitize_parsed(malicious, CATEGORIES, "2026-12-01")
    assert len(sanitized.items) == 1
    itm = sanitized.items[0]
    assert itm.item.startswith("'")
    assert itm.notes.startswith("'")
    assert itm.category == "Lain-lain"
    assert itm.date == "2026-12-01"
    assert itm.target_row is None


def test_sender_allowlist_and_secret():
    allow_csv = "6281234567890, +62 899-0000-1111"
    assert is_sender_allowed("6281234567890@s.whatsapp.net", allow_csv) is True
    assert is_sender_allowed("6289900001111", allow_csv) is True
    assert is_sender_allowed("6287777777777@s.whatsapp.net", allow_csv) is False
    assert is_sender_allowed("anyone", "") is True

    assert verify_secret("mysecret", "mysecret") is True
    assert verify_secret("wrong", "mysecret") is False
    assert verify_secret("", "mysecret") is False
    assert verify_secret("", "") is True


def test_rate_limiter():
    rl = RateLimiter(max_requests=3, window_seconds=60)
    assert rl.is_allowed("628111") is True
    assert rl.is_allowed("628111") is True
    assert rl.is_allowed("628111") is True
    assert rl.is_allowed("628111") is False
    assert rl.is_allowed("628222") is True


def test_endpoint_security_controls():
    rate_limiter.reset()
    with patch("app.core.config.settings.internal_api_key", "super-secret-key"), \
         patch("app.core.config.settings.allowed_numbers", "6281234567890"), \
         patch("app.core.config.settings.enable_test_endpoint", False):

        # 1. Missing X-API-Key -> 401
        r1 = client.post("/api/bot-message", json={"from_number": "6281234567890", "text": "halo"})
        assert r1.status_code == 401

        # 2. Valid X-API-Key, unauthorized sender -> silently ignored (no reply)
        r2 = client.post(
            "/api/bot-message",
            headers={"X-API-Key": "super-secret-key"},
            json={"from_number": "6289999999999", "text": "rekap bulan ini"},
        )
        assert r2.status_code == 200
        assert r2.json()["status"] == "ignored"
        assert "reply" not in r2.json()

        # 3. /api/test-expense disabled -> 404
        r3 = client.post(
            "/api/test-expense",
            headers={"X-API-Key": "super-secret-key"},
            json={"message": "kopi 20k"},
        )
        assert r3.status_code == 404


if __name__ == "__main__":
    test_formula_injection_sanitization()
    test_user_text_sanitization_and_length_cap()
    test_llm_output_defense_in_depth()
    test_sender_allowlist_and_secret()
    test_rate_limiter()
    test_endpoint_security_controls()
    print("All security tests passed!")
