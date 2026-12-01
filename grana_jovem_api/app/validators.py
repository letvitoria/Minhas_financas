"""Validação dos dados recebidos em JSON (back-end).

As regras de cada cadastro ficam em dicionários (SCHEMAS). A mesma função
valida qualquer cadastro, seguindo as regras do dicionário. As CHECK
constraints do banco continuam valendo como segunda barreira.
"""

import json
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import request

from config import Config

from .errors import ApiError

TRANSACTION_TYPES = ("income", "expense", "investment")
BILL_RECURRENCES = ("none", "monthly", "yearly")
MAX_AMOUNT = Decimal("9999999999.99")  # limite de numeric(12,2)
MAX_METADATA_BYTES = 10_000

TRANSACTION_SCHEMA = {
    "title":       {"type": "text", "required": True, "max_length": 120},
    "type":        {"type": "choice", "required": True, "choices": TRANSACTION_TYPES},
    "category":    {"type": "text", "required": False, "max_length": 60, "default": "Geral"},
    "amount":      {"type": "money", "required": True},
    "occurred_on": {"type": "date", "required": False},
    "metadata":    {"type": "object", "required": False, "default": {}},
}

BILL_SCHEMA = {
    "title":      {"type": "text", "required": True, "max_length": 120},
    "amount":     {"type": "money", "required": True},
    "due_date":   {"type": "date", "required": True},
    "recurrence": {"type": "choice", "required": False, "choices": BILL_RECURRENCES, "default": "monthly"},
}

# Campos que o cliente não pode enviar, com a explicação do motivo.
READ_ONLY_FIELDS = {
    "id": "É gerado pelo banco.",
    "user_id": "Vem do token de login.",
    "created_at": "É gerado pelo banco.",
    "bill_id": "É preenchido pela stored procedure sp_pay_bill.",
    "is_paid": "Use POST /api/bills/<id>/pay para pagar a conta.",
}


def _text(value, rules):
    if not isinstance(value, str):
        raise ValueError("deve ser um texto")
    value = value.strip()
    if not value:
        raise ValueError("não pode ser vazio")
    if len(value) > rules["max_length"]:
        raise ValueError(f"deve ter no máximo {rules['max_length']} caracteres")
    return value


def _choice(value, rules):
    if value not in rules["choices"]:
        raise ValueError(f"deve ser um destes valores: {', '.join(rules['choices'])}")
    return value


def _money(value, _rules):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("deve ser um número")
    try:
        amount = Decimal(str(value).strip())
    except InvalidOperation:
        raise ValueError("deve ser um número")
    if not amount.is_finite():
        raise ValueError("deve ser um número")
    if amount <= 0:
        raise ValueError("deve ser maior que zero")
    if amount > MAX_AMOUNT:
        raise ValueError("é maior que o permitido")
    if amount.as_tuple().exponent < -2:
        raise ValueError("deve ter no máximo 2 casas decimais")
    return amount


def _date(value, _rules):
    if not isinstance(value, str) or len(value) != 10:
        raise ValueError("deve estar no formato AAAA-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("deve ser uma data válida no formato AAAA-MM-DD")
    if not 1900 <= parsed.year <= 2100:
        raise ValueError("deve estar entre os anos 1900 e 2100")
    return parsed


def _object(value, _rules):
    if not isinstance(value, dict):
        raise ValueError("deve ser um objeto JSON, ex.: {\"tags\": [\"mercado\"]}")
    if len(json.dumps(value)) > MAX_METADATA_BYTES:
        raise ValueError(f"deve ter no máximo {MAX_METADATA_BYTES} caracteres")
    return value


CONVERTERS = {
    "text": _text,
    "choice": _choice,
    "money": _money,
    "date": _date,
    "object": _object,
}


def get_json_body() -> dict:
    body = request.get_json(silent=True)
    if body is None:
        raise ApiError(400, "Envie um corpo JSON válido (Content-Type: application/json).")
    if not isinstance(body, dict):
        raise ApiError(400, "O corpo da requisição deve ser um objeto JSON.")
    return body


def validate(payload: dict, schema: dict, partial: bool = False) -> dict:
    """Valida o payload e devolve um dicionário só com os campos aceitos.

    partial=False (POST): campos obrigatórios precisam vir; aplica defaults.
    partial=True  (PUT):  só valida os campos enviados.
    """
    errors: dict[str, str] = {}
    data: dict = {}

    for field in payload:
        if field in READ_ONLY_FIELDS:
            errors[field] = f"Campo não pode ser enviado. {READ_ONLY_FIELDS[field]}"
        elif field not in schema:
            errors[field] = "Campo desconhecido."

    for field, rules in schema.items():
        if field not in payload:
            if not partial:
                if rules["required"]:
                    errors[field] = "Campo obrigatório."
                elif "default" in rules:
                    data[field] = rules["default"]
            continue
        value = payload[field]
        if value is None:
            errors[field] = "Não pode ser nulo."
            continue
        try:
            data[field] = CONVERTERS[rules["type"]](value, rules)
        except ValueError as exc:
            errors[field] = f"Valor inválido: {exc}."

    if errors:
        raise ApiError(400, "Dados inválidos.", {"fields": errors})
    if partial and not data:
        raise ApiError(400, "Envie ao menos um campo para atualizar.")
    return data


def pagination() -> tuple[int, int]:
    """Lê ?limit= e ?offset= da URL."""
    try:
        limit = int(request.args.get("limit", Config.DEFAULT_PAGE_SIZE))
        offset = int(request.args.get("offset", 0))
    except ValueError:
        raise ApiError(400, "limit e offset devem ser números inteiros.")
    if not 1 <= limit <= Config.MAX_PAGE_SIZE:
        raise ApiError(400, f"limit deve estar entre 1 e {Config.MAX_PAGE_SIZE}.")
    if offset < 0:
        raise ApiError(400, "offset não pode ser negativo.")
    return limit, offset


def query_date(name: str) -> date | None:
    value = request.args.get(name)
    if value is None:
        return None
    try:
        return _date(value, {})
    except ValueError as exc:
        raise ApiError(400, f"Parâmetro {name} {exc}.")


def query_choice(name: str, choices: tuple) -> str | None:
    value = request.args.get(name)
    if value is not None and value not in choices:
        raise ApiError(400, f"Parâmetro {name} deve ser um destes valores: {', '.join(choices)}.")
    return value
