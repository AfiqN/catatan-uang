from typing import Any, Dict, Optional

from app.core.utils import format_ym_indonesian, get_categories


def _build_monthly_report_from_transactions(
    requested_ym: str,
    transactions: list[Dict[str, Any]],
    budget_template: Optional[Dict[str, Any]] = None,
    category_filter: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Menyusun laporan bulanan akurat dari tab Transaksi saat tab Anggaran di Sheets
    masih aktif pada bulan lain (mis. bulan baru belum digeser dari November ke Desember).
    """
    actual_by_cat: Dict[str, int] = {}
    filtered_txs = []
    filter_lower = category_filter.lower().strip() if category_filter else None

    for tx in transactions:
        cat = str(tx.get("category") or "Lain-lain")
        amt = int(tx.get("amount") or 0)
        actual_by_cat[cat] = actual_by_cat.get(cat, 0) + amt
        if filter_lower and filter_lower in cat.lower():
            filtered_txs.append(tx)

    template_cats = (budget_template or {}).get("categories") or []
    ordered_budgets: Dict[str, int] = {}
    for entry in template_cats:
        c_name = str(entry.get("category") or "")
        if c_name:
            ordered_budgets[c_name] = int(entry.get("budget") or 0)
    if not ordered_budgets:
        for c_name in get_categories():
            ordered_budgets[c_name] = 0
    for c_name in actual_by_cat:
        if c_name not in ordered_budgets:
            ordered_budgets[c_name] = 0

    categories_data = []
    total_budget = 0
    total_actual = 0
    for c_name, c_budget in ordered_budgets.items():
        if filter_lower and filter_lower not in c_name.lower():
            continue
        c_actual = actual_by_cat.get(c_name, 0)
        c_remaining = c_budget - c_actual
        c_percent = round((c_actual / c_budget) * 100) if c_budget > 0 else 0
        categories_data.append({
            "category": c_name,
            "budget": c_budget,
            "actual": c_actual,
            "remaining": c_remaining,
            "percent": c_percent,
            "status": "",
        })
        total_budget += c_budget
        total_actual += c_actual

    total_remaining = total_budget - total_actual
    total_percent = round((total_actual / total_budget) * 100) if total_budget > 0 else 0

    sheet_active_name = (budget_template or {}).get("month_name", "")
    eval_note = f"Dihitung langsung dari catatan transaksi {format_ym_indonesian(requested_ym)}"
    if sheet_active_name:
        eval_note += f" (tab Ringkasan/Anggaran di Sheets masih aktif pada {sheet_active_name})."
    else:
        eval_note += "."

    return {
        "status": "success",
        "action": "REPORT",
        "report_type": "monthly",
        "month_prefix": requested_ym,
        "month_name": format_ym_indonesian(requested_ym),
        "total_budget": total_budget,
        "total_actual": total_actual,
        "total_remaining": total_remaining,
        "total_percent": total_percent,
        "actual_income": None,
        "plan_income": None,
        "target_tabungan": None,
        "surplus": None,
        "evaluation": eval_note,
        "categories": categories_data,
        "transactions": filtered_txs if filter_lower else [],
    }
