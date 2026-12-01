"""Login para testes (Postman): POST /api/auth/login

Repassa e-mail e senha ao Supabase Auth e devolve o access_token, que deve
ser enviado nas outras rotas como `Authorization: Bearer <access_token>`.
O app Flutter não precisa desta rota: ele já faz login direto no Supabase.
"""

import requests
from flask import Blueprint, jsonify

from config import Config

from ..errors import ApiError
from ..validators import get_json_body

bp = Blueprint("auth", __name__, url_prefix="/api/auth")


@bp.post("/login")
def login():
    body = get_json_body()
    email = body.get("email")
    password = body.get("password")
    if not isinstance(email, str) or "@" not in email or not isinstance(password, str) or not password:
        raise ApiError(400, "Informe email e password.")
    if not Config.SUPABASE_URL or not Config.SUPABASE_PUBLISHABLE_KEY:
        raise ApiError(500, "Configure SUPABASE_URL e SUPABASE_PUBLISHABLE_KEY no .env.")

    try:
        resp = requests.post(
            f"{Config.SUPABASE_URL}/auth/v1/token",
            params={"grant_type": "password"},
            headers={"apikey": Config.SUPABASE_PUBLISHABLE_KEY},
            json={"email": email.strip(), "password": password},
            timeout=10,
        )
    except requests.RequestException:
        raise ApiError(503, "Não foi possível falar com o Supabase Auth.")

    if resp.status_code in (400, 401):
        raise ApiError(401, "E-mail ou senha incorretos, ou e-mail não confirmado.")
    if not resp.ok:
        raise ApiError(502, "Erro no Supabase Auth.", {"supabase_status": resp.status_code})

    data = resp.json()
    return jsonify({
        "access_token": data["access_token"],
        "token_type": "bearer",
        "expires_in": data.get("expires_in"),
        "user": {"id": data["user"]["id"], "email": data["user"].get("email")},
    }), 200
