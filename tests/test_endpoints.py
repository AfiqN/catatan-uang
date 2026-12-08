from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.models import ExpenseAction, ParsedExpense
from app.services.memory import transaction_memory

client = TestClient(app)


def test_root_health():
    resp = client.get("/")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "online"
    assert "QUERY" in data["features"]
    assert "BREAKDOWN" in data["features"]


def test_query_breakdown_endpoint_with_mocked_services():
    mock_parsed = ParsedExpense(
        action=ExpenseAction.QUERY,
        is_valid=True,
        report_category="Belanja & Hiburan",
        query_keyword=None,
        query_start_date="2026-11-01",
        query_end_date="2026-11-30",
        query_wants_breakdown=True,
    )
    mock_search_res = {
        "status": "success",
        "count": 2,
        "total_count": 2,
        "total_amount": 400000,
        "transactions": [
            {"date": "2026-11-28", "item": "Sepatu", "amount": 300000, "category": "Belanja & Hiburan"},
            {"date": "2026-11-12", "item": "Kaos", "amount": 100000, "category": "Belanja & Hiburan"},
        ],
    }

    with patch("app.services.chat.parse_expense_message", new=AsyncMock(return_value=mock_parsed)), \
         patch("app.services.chat.sheets_service.search_history", new=AsyncMock(return_value=mock_search_res)):
        resp = client.post(
            "/api/bot-message",
            json={
                "message_id": "test-breakdown-001",
                "from_number": "unit_test_user",
                "text": "belanja & hiburan bulan ini apa aja",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "success"
        assert "Breakdown Transaksi - Belanja & Hiburan" in data["reply"]
        assert "Sepatu" in data["reply"]
        assert "Kaos" in data["reply"]
        assert "Rp400.000" in data["reply"]

    # Pastikan konteks chat tersimpan di short-term memory untuk follow-up
    turns = transaction_memory.get_recent_chat_turns("unit_test_user")
    assert len(turns) >= 1
    assert turns[-1]["meta"]["category"] == "Belanja & Hiburan"
    transaction_memory.clear_chat_turns("unit_test_user")


def test_monthly_report_mismatch_recomputes_from_transactions():
    mock_parsed = ParsedExpense(
        action=ExpenseAction.REPORT,
        is_valid=True,
        report_period="this_month",
        report_month="2026-12",
    )
    stale_november_report = {
        "status": "success",
        "action": "REPORT",
        "report_type": "monthly",
        "month_name": "November 2026",
        "total_budget": 1000000,
        "total_actual": 900000,
        "total_remaining": 100000,
        "total_percent": 90,
        "actual_income": 9000000,
        "categories": [
            {"category": "Makanan & Minuman", "budget": 600000, "actual": 500000},
            {"category": "Transportasi", "budget": 400000, "actual": 400000},
        ],
    }
    december_txs = {
        "status": "success",
        "total_count": 2,
        "total_amount": 55000,
        "transactions": [
            {"date": "2026-12-04", "item": "Chickyo", "category": "Makanan & Minuman", "amount": 37000},
            {"date": "2026-12-04", "item": "Parkir", "category": "Transportasi", "amount": 18000},
        ],
    }

    with patch("app.services.chat.parse_expense_message", new=AsyncMock(return_value=mock_parsed)), \
         patch("app.services.chat.sheets_service.get_report", new=AsyncMock(return_value=stale_november_report)), \
         patch("app.services.chat.sheets_service.search_history", new=AsyncMock(return_value=december_txs)):
        resp = client.post(
            "/api/bot-message",
            json={
                "message_id": "test-dec-mismatch-001",
                "from_number": "unit_test_user",
                "text": "bulan desember",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "success"
        assert "*Laporan Anggaran (Desember 2026)*" in data["reply"]
        assert "November 2026" in data["reply"]
        assert "Total Aktual: Rp55.000" in data["reply"]
        assert "Pemasukan Aktual: Rp9.000.000" not in data["reply"]

    transaction_memory.clear_chat_turns("unit_test_user")


if __name__ == "__main__":
    test_root_health()
    test_query_breakdown_endpoint_with_mocked_services()
    test_monthly_report_mismatch_recomputes_from_transactions()
    print("All endpoint tests passed!")
