"""CRUD de movimentações financeiras: /api/transactions"""

from flask import Blueprint, g, jsonify, request, url_for

from .. import database as db
from ..auth import require_auth
from ..errors import ApiError
from ..validators import (
    TRANSACTION_SCHEMA,
    TRANSACTION_TYPES,
    get_json_body,
    pagination,
    query_choice,
    query_date,
    validate,
)

bp = Blueprint("transactions", __name__, url_prefix="/api/transactions")

TABLE = "transactions"
COLUMNS = ["id", "user_id", "bill_id", "title", "type", "category", "amount",
           "occurred_on", "metadata", "created_at"]
NOT_FOUND = "Movimentação não encontrada."


@bp.get("")
@require_auth
def list_transactions():
    """Lista com filtros opcionais:
    ?type=expense  ?category=Alimentação  ?tag=mercado  ?from=2026-11-01  ?to=2026-11-30
    ?limit=50  ?offset=0
    """
    limit, offset = pagination()
    filters: list[tuple[str, object]] = [("user_id = %s", g.user_id)]

    tx_type = query_choice("type", TRANSACTION_TYPES)
    if tx_type:
        filters.append(("type = %s", tx_type))
    if category := request.args.get("category"):
        filters.append(("category = %s", category))
    if tag := request.args.get("tag"):
        # Busca no JSONB com o operador @> (usa o índice GIN).
        filters.append(("metadata @> %s", {"tags": [tag]}))
    if start := query_date("from"):
        filters.append(("occurred_on >= %s", start))
    if end := query_date("to"):
        filters.append(("occurred_on <= %s", end))

    with db.user_cursor(g.claims) as cur:
        rows = db.select_rows(cur, TABLE, COLUMNS, filters,
                              "occurred_on desc, created_at desc", limit, offset)
    return jsonify({"data": rows, "count": len(rows), "limit": limit, "offset": offset}), 200


@bp.get("/<uuid:tx_id>")
@require_auth
def get_transaction(tx_id):
    with db.user_cursor(g.claims) as cur:
        row = db.select_by_id(cur, TABLE, COLUMNS, tx_id, g.user_id)
    if row is None:
        raise ApiError(404, NOT_FOUND)
    return jsonify(row), 200


@bp.post("")
@require_auth
def create_transaction():
    data = validate(get_json_body(), TRANSACTION_SCHEMA)
    data["user_id"] = g.user_id
    with db.user_cursor(g.claims) as cur:
        row = db.insert_row(cur, TABLE, COLUMNS, data)
    response = jsonify(row)
    response.headers["Location"] = url_for(".get_transaction", tx_id=row["id"])
    return response, 201


@bp.put("/<uuid:tx_id>")
@require_auth
def update_transaction(tx_id):
    data = validate(get_json_body(), TRANSACTION_SCHEMA, partial=True)
    with db.user_cursor(g.claims) as cur:
        row = db.update_row(cur, TABLE, COLUMNS, tx_id, g.user_id, data)
    if row is None:
        raise ApiError(404, NOT_FOUND)
    return jsonify(row), 200


@bp.delete("/<uuid:tx_id>")
@require_auth
def delete_transaction(tx_id):
    with db.user_cursor(g.claims) as cur:
        deleted = db.delete_row(cur, TABLE, tx_id, g.user_id)
    if not deleted:
        raise ApiError(404, NOT_FOUND)
    return jsonify({"message": "Movimentação excluída.", "id": tx_id}), 200
