"""Fábrica da aplicação Flask da Web API do Grana Jovem."""

import logging
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from flask import Flask, jsonify
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS

from config import Config

from . import database as db
from .errors import register_error_handlers
from .routes import auth_routes, bills, reports, transactions


class ApiJSONProvider(DefaultJSONProvider):
    """Converte tipos do PostgreSQL para JSON: numeric → número, date → 'AAAA-MM-DD'."""

    ensure_ascii = False
    sort_keys = False

    @staticmethod
    def default(o):
        if isinstance(o, Decimal):
            return float(o)
        if isinstance(o, (date, datetime)):
            return o.isoformat()
        if isinstance(o, UUID):
            return str(o)
        return DefaultJSONProvider.default(o)


# Mapa das rotas, exibido em GET / (documentação rápida da API).
ENDPOINTS = {
    "GET /api/health": "Verifica se a API e o banco estão no ar",
    "POST /api/auth/login": "Gera o token de acesso (email, password)",
    "GET /api/transactions": "Lista movimentações (?type, ?category, ?tag, ?from, ?to, ?limit, ?offset)",
    "GET /api/transactions/<id>": "Busca uma movimentação",
    "POST /api/transactions": "Cria movimentação",
    "PUT /api/transactions/<id>": "Atualiza movimentação",
    "DELETE /api/transactions/<id>": "Exclui movimentação",
    "GET /api/bills": "Lista contas (?status=pending|paid, ?due_until)",
    "GET /api/bills/<id>": "Busca uma conta",
    "POST /api/bills": "Cria conta",
    "PUT /api/bills/<id>": "Atualiza conta",
    "DELETE /api/bills/<id>": "Exclui conta",
    "POST /api/bills/<id>/pay": "Paga a conta (stored procedure sp_pay_bill)",
    "GET /api/reports/financial": "Relatório gerencial (stored procedure sp_generate_report, ?min_total)",
    "GET /api/reports/statement": "Extrato da VIEW v_financial_report (?month, ?only_bills)",
}


def create_app() -> Flask:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    missing = Config.validate()
    if missing:
        raise RuntimeError(f"Variáveis de ambiente faltando no .env: {', '.join(missing)}")

    app = Flask(__name__)
    app.json = ApiJSONProvider(app)
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024  # corpo JSON de até 64 KB
    CORS(app, resources={r"/api/*": {"origins": Config.CORS_ORIGINS}})

    db.init_pool()

    app.register_blueprint(auth_routes.bp)
    app.register_blueprint(transactions.bp)
    app.register_blueprint(bills.bp)
    app.register_blueprint(reports.bp)
    register_error_handlers(app)

    @app.get("/")
    def index():
        return jsonify({"name": "Grana Jovem API", "version": "1.0", "endpoints": ENDPOINTS}), 200

    @app.get("/api/health")
    def health():
        with db.system_cursor() as cur:
            cur.execute("select 1 as ok")
            cur.fetchone()
        return jsonify({"status": "ok", "database": "ok"}), 200

    return app
