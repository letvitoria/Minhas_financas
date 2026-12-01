"""Erros da API e conversão de erros do PostgreSQL em respostas HTTP JSON."""

import logging

import psycopg
from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException

log = logging.getLogger(__name__)


class ApiError(Exception):
    """Erro de regra de negócio/validação com status HTTP definido."""

    def __init__(self, status: int, message: str, details: dict | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.details = details


# SQLSTATE do PostgreSQL → status HTTP.
PG_STATUS_BY_SQLSTATE = {
    "23514": 400,  # check_violation
    "23502": 400,  # not_null_violation
    "23503": 400,  # foreign_key_violation
    "22P02": 400,  # invalid_text_representation (ex.: uuid inválido)
    "22003": 400,  # numeric_value_out_of_range
    "22007": 400,  # invalid_datetime_format
    "22008": 400,  # datetime_field_overflow
    "22023": 400,  # invalid_parameter_value (sp_generate_report)
    "23505": 409,  # unique_violation
    "42501": 403,  # insufficient_privilege / RLS (sp_pay_bill)
    "P0002": 404,  # no_data_found (sp_pay_bill: conta não encontrada)
    "P0001": 409,  # raise_exception (sp_pay_bill: conta já paga)
}

# Mensagens amigáveis para cada CHECK constraint do schema.sql.
CHECK_MESSAGES = {
    "transactions_amount_check": "O valor (amount) deve ser maior que zero.",
    "transactions_type_check": "O tipo (type) deve ser income, expense ou investment.",
    "transactions_title_check": "O título (title) deve ter entre 1 e 120 caracteres.",
    "transactions_metadata_object": "metadata deve ser um objeto JSON.",
    "bills_amount_check": "O valor (amount) deve ser maior que zero.",
    "bills_title_check": "O título (title) deve ter entre 1 e 120 caracteres.",
    "bills_recurrence_check": "A recorrência deve ser none, monthly ou yearly.",
    "saved_not_over_target": "O valor guardado não pode ser maior que a meta.",
}


def _error_body(message: str, status: int, details: dict | None = None):
    body = {"error": message, "status": status}
    if details:
        body["details"] = details
    return jsonify(body), status


def register_error_handlers(app: Flask) -> None:
    @app.errorhandler(ApiError)
    def handle_api_error(err: ApiError):
        return _error_body(err.message, err.status, err.details)

    @app.errorhandler(psycopg.Error)
    def handle_db_error(err: psycopg.Error):
        sqlstate = err.sqlstate or ""
        status = PG_STATUS_BY_SQLSTATE.get(sqlstate)
        if status is None:
            log.exception("Erro inesperado no banco de dados")
            return _error_body("Erro interno no banco de dados.", 500)

        diag = err.diag
        if sqlstate == "23514" and diag.constraint_name in CHECK_MESSAGES:
            message = CHECK_MESSAGES[diag.constraint_name]
        else:
            message = diag.message_primary or "Dados inválidos."
        details = {"sqlstate": sqlstate}
        if diag.constraint_name:
            details["constraint"] = diag.constraint_name
        return _error_body(message, status, details)

    @app.errorhandler(psycopg.OperationalError)
    def handle_db_unavailable(err: psycopg.OperationalError):
        log.error("Banco de dados indisponível: %s", err)
        return _error_body("Banco de dados indisponível. Tente novamente.", 503)

    @app.errorhandler(HTTPException)
    def handle_http_error(err: HTTPException):
        messages = {
            400: "Requisição inválida. Verifique se o corpo é um JSON válido.",
            404: "Recurso não encontrado.",
            405: "Método HTTP não permitido para esta rota.",
            415: "Envie o corpo como JSON (Content-Type: application/json).",
        }
        return _error_body(messages.get(err.code, err.description), err.code or 500)

    @app.errorhandler(Exception)
    def handle_unexpected(err: Exception):
        log.exception("Erro inesperado")
        return _error_body("Erro interno do servidor.", 500)
