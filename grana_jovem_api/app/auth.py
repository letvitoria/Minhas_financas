"""Autenticação: valida o token JWT do Supabase Auth enviado no cabeçalho

    Authorization: Bearer <access_token>

O token é o mesmo que o app Flutter recebe ao fazer login. Para testes no
Postman, gere um com POST /api/auth/login.
"""

import uuid
from functools import wraps

import jwt
from flask import g, request

from config import Config

from .errors import ApiError

_jwks_client: jwt.PyJWKClient | None = None


def _get_jwks_client() -> jwt.PyJWKClient:
    global _jwks_client
    if _jwks_client is None:
        _jwks_client = jwt.PyJWKClient(
            f"{Config.SUPABASE_URL}/auth/v1/.well-known/jwks.json",
            cache_keys=True,
            lifespan=600,
        )
    return _jwks_client


def verify_token(token: str) -> dict:
    """Valida assinatura, expiração e audiência do JWT e devolve as claims."""
    try:
        if Config.SUPABASE_JWT_SECRET:
            claims = jwt.decode(
                token,
                Config.SUPABASE_JWT_SECRET,
                algorithms=["HS256"],
                audience=Config.JWT_AUDIENCE,
            )
        else:
            signing_key = _get_jwks_client().get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=["ES256", "RS256"],
                audience=Config.JWT_AUDIENCE,
            )
    except jwt.ExpiredSignatureError:
        raise ApiError(401, "Token expirado. Faça login novamente.")
    except jwt.PyJWKClientConnectionError:
        raise ApiError(503, "Não foi possível obter as chaves do Supabase Auth.")
    except jwt.PyJWKClientError:
        raise ApiError(
            401,
            "Token assinado com chave desconhecida. Se o projeto usa o "
            "'Legacy JWT secret', preencha SUPABASE_JWT_SECRET no .env.",
        )
    except jwt.InvalidTokenError:
        raise ApiError(401, "Token inválido.")

    sub = claims.get("sub")
    try:
        uuid.UUID(str(sub))
    except ValueError:
        raise ApiError(401, "Token sem usuário válido (claim 'sub').")
    return claims


def require_auth(view):
    """Decorator: exige um usuário logado e guarda o id em g.user_id."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            raise ApiError(401, "Envie o cabeçalho Authorization: Bearer <token>.")
        claims = verify_token(token.strip())
        g.claims = claims
        g.user_id = claims["sub"]
        return view(*args, **kwargs)

    return wrapper
