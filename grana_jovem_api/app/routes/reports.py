"""Relatórios: /api/reports"""

from decimal import Decimal, InvalidOperation

from flask import Blueprint, g, jsonify, request

from .. import database as db
from ..auth import require_auth
from ..errors import ApiError
from ..validators import pagination

bp = Blueprint("reports", __name__, url_prefix="/api/reports")

VIEW_COLUMNS = ["transaction_id", "transaction_title", "type", "category", "amount", "occurred_on",
                "month", "metadata", "bill_id", "bill_title", "bill_due_date", "bill_recurrence",
                "is_bill_payment", "paid_late"]


@bp.get("/financial")
@require_auth
def financial_report():
    """Relatório gerencial gerado pela stored procedure public.sp_generate_report.

    ?min_total=100 → só grupos (mês/tipo/categoria) com total >= 100 (HAVING).
    """
    raw = request.args.get("min_total", "0")
    try:
        min_total = Decimal(raw)
    except InvalidOperation:
        raise ApiError(400, "min_total deve ser um número.")
    if not min_total.is_finite() or min_total < 0:
        raise ApiError(400, "min_total deve ser um número maior ou igual a zero.")

    with db.user_cursor(g.claims) as cur:
        cur.execute("call public.sp_generate_report(%s, null)", (min_total,))
        report = cur.fetchone()["p_report"]
    return jsonify(report), 200


@bp.get("/statement")
@require_auth
def statement():
    """Extrato detalhado lido da VIEW v_financial_report (JOIN transactions × bills).

    ?month=2026-11  ?only_bills=true  ?limit  ?offset
    """
    limit, offset = pagination()
    filters: list[tuple[str, object]] = [("user_id = %s", g.user_id)]
    if month := request.args.get("month"):
        filters.append(("month = %s", month))
    if request.args.get("only_bills", "").lower() == "true":
        filters.append(("is_bill_payment = %s", True))

    with db.user_cursor(g.claims) as cur:
        rows = db.select_rows(cur, "v_financial_report", VIEW_COLUMNS, filters,
                              "occurred_on desc", limit, offset)
    return jsonify({"data": rows, "count": len(rows), "limit": limit, "offset": offset}), 200
