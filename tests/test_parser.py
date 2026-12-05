from app.core.utils import format_rupiah, strip_emojis
from app.models import ExpenseAction
from app.services.parser import _fallback_regex_parser
from app.services.whatsapp import format_query_breakdown


def test_utils():
    assert format_rupiah(25000) == "Rp25.000"
    assert format_rupiah(-400032) == "-Rp400.032"
    assert strip_emojis("Halo \U0001f600 dunia") == "Halo  dunia"


def test_fallback_create_and_multi_line():
    res1 = _fallback_regex_parser("makan warteg 20 ribu", "2026-11-30")
    assert res1.is_valid is True
    assert res1.action == ExpenseAction.CREATE
    assert len(res1.items) == 1
    assert res1.items[0].amount == 20000
    assert res1.items[0].category == "Makanan & Minuman"

    res2 = _fallback_regex_parser("listrik 200rb\nbensin pertalite 35k", "2026-11-30")
    assert res2.is_valid is True
    assert res2.action == ExpenseAction.CREATE
    assert len(res2.items) == 2
    assert res2.items[0].amount == 200000
    assert res2.items[1].amount == 35000
    assert res2.items[1].category == "Transportasi"


def test_fallback_breakdown_query():
    res = _fallback_regex_parser("breakdown list kategori belanja & hiburan bulan ini apa saja", "2026-11-30")
    assert res.is_valid is True
    assert res.action == ExpenseAction.QUERY
    assert res.report_category == "Belanja & Hiburan"
    assert res.query_start_date == "2026-11-01"
    assert res.query_end_date == "2026-11-30"
    assert res.query_keyword is None
    assert res.query_wants_breakdown is True


def test_fallback_report_and_income():
    rep = _fallback_regex_parser("rekap bulan ini", "2026-11-30")
    assert rep.action == ExpenseAction.REPORT
    assert rep.report_period == "this_month"

    inc = _fallback_regex_parser("gaji masuk 5jt", "2026-11-30")
    assert inc.action == ExpenseAction.INCOME
    assert inc.items[0].amount == 5_000_000


def test_format_query_breakdown():
    txs = [
        {"date": "2026-11-28", "item": "Baju Kerja", "amount": 250000, "category": "Belanja & Hiburan"},
        {"date": "2026-11-15", "item": "Mouse Wireless", "amount": 150000, "category": "Belanja & Hiburan"},
    ]
    out = format_query_breakdown(
        transactions=txs,
        total_amount=400000,
        total_count=2,
        category="Belanja & Hiburan",
        start_date="2026-11-01",
        end_date="2026-11-30",
    )
    assert "*Breakdown Transaksi - Belanja & Hiburan*" in out
    assert "2026-11-01 s/d 2026-11-30" in out
    assert "Rp400.000" in out
    assert "Baju Kerja" in out
    assert "Mouse Wireless" in out


if __name__ == "__main__":
    test_utils()
    test_fallback_create_and_multi_line()
    test_fallback_breakdown_query()
    test_fallback_report_and_income()
    test_format_query_breakdown()
    print("All parser & formatter tests passed!")
