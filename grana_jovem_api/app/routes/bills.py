"""CRUD de contas a pagar + pagamento via stored procedure: /api/bills"""

from flask import Blueprint, g, jsonify, url_for

from .. import database as db
from ..auth import require_auth
from ..errors import ApiError
from ..validators import BILL_SCHEMA, get_json_body, pagination, query_choice, query_date, validate
from .transactions import COLUMNS as TRANSACTION_COLUMNS

bp = Blueprint("bills", __name__, url_prefix="/api/bills")

TABLE = "bills"
COLUMNS = ["id", "user_id", "title", "amount", "due_date", "recurrence", "is_paid", "created_at"]
NOT_FOUND = "Conta não encontrada."


@bp.get("")
@require_auth
def list_bills():
    """Lista com filtros opcionais: ?status=pending|paid  ?due_until=2026-12-31  ?limit  ?offset"""
    limit, offset = pagination()
    filters: list[tuple[str, object]] = [("user_id = %s", g.user_id)]

    status = query_choice("status", ("pending", "paid"))
    if status:
        filters.append(("is_paid = %s", status == "paid"))
    if due_until := query_date("due_until"):
        filters.append(("due_date <= %s", due_until))

    with db.user_cursor(g.claims) as cur:
        rows = db.select_rows(cur, TABLE, COLUMNS, filters, "due_date asc, created_at asc", limit, offset)
    return jsonify({"data": rows, "count": len(rows), "limit": limit, "offset": offset}), 200


@bp.get("/<uuid:bill_id>")
@require_auth
def get_bill(bill_id):
    with db.user_cursor(g.claims) as cur:
        row = db.select_by_id(cur, TABLE, COLUMNS, bill_id, g.user_id)
    if row is None:
        raise ApiError(404, NOT_FOUND)
    return jsonify(row), 200


@bp.post("")
@require_auth
def create_bill():
    data = validate(get_json_body(), BILL_SCHEMA)
    data["user_id"] = g.user_id
    with db.user_cursor(g.claims) as cur:
        row = db.insert_row(cur, TABLE, COLUMNS, data)
    response = jsonify(row)
    response.headers["Location"] = url_for(".get_bill", bill_id=row["id"])
    return response, 201


@bp.put("/<uuid:bill_id>")
@require_auth
def update_bill(bill_id):
    data = validate(get_json_body(), BILL_SCHEMA, partial=True)
    with db.user_cursor(g.claims) as cur:
        row = db.update_row(cur, TABLE, COLUMNS, bill_id, g.user_id, data)
    if row is None:
        raise ApiError(404, NOT_FOUND)
    return jsonify(row), 200


@bp.delete("/<uuid:bill_id>")
@require_auth
def delete_bill(bill_id):
    with db.user_cursor(g.claims) as cur:
        deleted = db.delete_row(cur, TABLE, bill_id, g.user_id)
    if not deleted:
        raise ApiError(404, NOT_FOUND)
    return jsonify({"message": "Conta excluída.", "id": bill_id}), 200


@bp.post("/<uuid:bill_id>/pay")
@require_auth
def pay_bill(bill_id):
    """Paga a conta chamando a stored procedure public.sp_pay_bill.

    A procedure marca a conta como paga e cria a despesa em uma única
    transação. Erros dela viram 404 (não encontrada) ou 409 (já paga).
    """
    with db.user_cursor(g.claims) as cur:
        cur.execute("call public.sp_pay_bill(%s, %s, null)", (bill_id, g.user_id))
        transaction_id = cur.fetchone()["p_transaction_id"]
        bill = db.select_by_id(cur, TABLE, COLUMNS, bill_id, g.user_id)
        transaction = db.select_by_id(cur, "transactions", TRANSACTION_COLUMNS, transaction_id, g.user_id)
    return jsonify({"message": "Conta paga com sucesso.", "bill": bill, "transaction": transaction}), 200
