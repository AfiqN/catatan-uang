import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch

from google.genai import errors as genai_errors

from app.core.utils import get_categories
from app.services import parser
from app.services.sheets import filter_transactions_by_query


def test_env_custom_categories_propagate_to_prompt_and_parser():
    custom_csv = "Kuliner, Transportasi, Hunian, Tagihan, Belanja, Kesehatan, Edukasi, Lain-lain"
    with patch("app.core.config.settings.expense_categories", custom_csv):
        cats = get_categories()
        assert cats[0] == "Kuliner"
        assert "Edukasi" in cats
        assert "Kuliner" in parser._build_system_prompt()
        with patch.object(parser, "_get_genai_client", return_value=None):
            res = asyncio.run(parser.parse_expense_message("kopi 18rb"))
            assert res is not None and res.items[0].category in cats


def test_filter_transactions_ignores_multi_item_raw_text():
    rows = [
        {"row": 2, "item": "Bensin", "category": "Transportasi", "amount": 25000, "raw_text": "bensin 25rb, kopi 15rb"},
        {"row": 3, "item": "Kopi", "category": "Makanan & Minuman", "amount": 15000, "raw_text": "bensin 25rb, kopi 15rb"},
    ]
    filtered = filter_transactions_by_query(rows, "bensin")
    assert len(filtered) == 1
    assert filtered[0]["item"] == "Bensin"


def test_parse_expense_message_retries_only_transient_server_error(monkeypatch):
    calls = 0

    def fake_generate(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise genai_errors.ServerError(503, {"error": {"message": "unavailable"}})
        return SimpleNamespace(text=json.dumps({
            "action": "CREATE",
            "is_valid": True,
            "items": [{"item": "Kopi", "amount": 17000, "category": "Makanan & Minuman", "date": "2026-12-08"}],
        }))

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate))
    monkeypatch.setattr(parser, "_get_genai_client", lambda: fake_client)

    async def no_sleep(_delay):
        return None

    monkeypatch.setattr(parser.asyncio, "sleep", no_sleep)
    parsed = asyncio.run(parser.parse_expense_message("kopi 17rb", use_regex_fallback=False))
    assert calls == 2
    assert parsed is not None and parsed.items[0].item == "Kopi"

    calls = 0

    def client_error(**kwargs):
        nonlocal calls
        calls += 1
        raise genai_errors.ClientError(402, {"error": {"message": "payment required"}})

    fake_client.models.generate_content = client_error
    failed = asyncio.run(parser.parse_expense_message("kopi 17rb", use_regex_fallback=False))
    assert calls == 1
    assert failed is None


def test_fallback_report_month_extraction():
    rep = parser._fallback_regex_parser("rekap bulan november", "2026-12-08")
    assert rep.report_month == "2026-11"
    rep_dec = parser._fallback_regex_parser("kalau bulan ini?", "2026-12-08")
    assert rep_dec.report_month == "2026-12"
