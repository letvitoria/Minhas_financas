"""Arquivo de configurações: centraliza as variáveis de ambiente da API.

Os valores vêm do arquivo `.env` (copie `.env.example`) ou das variáveis do
sistema. Nenhum segredo fica escrito no código.
"""

import os

from dotenv import load_dotenv

load_dotenv()


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


class Config:
    # Servidor Flask
    HOST = os.getenv("HOST", "127.0.0.1")
    PORT = int(os.getenv("PORT", "5000"))
    DEBUG = _bool(os.getenv("FLASK_DEBUG"), default=False)

    # Banco de dados (Supabase → Connect → Connection string, modo "Session"
    # ou "Transaction pooler"). Ex.:
    # postgresql://postgres.<ref>:<senha>@aws-0-sa-east-1.pooler.supabase.com:6543/postgres
    DATABASE_URL = os.getenv("DATABASE_URL", "")
    DB_POOL_MIN = int(os.getenv("DB_POOL_MIN", "1"))
    DB_POOL_MAX = int(os.getenv("DB_POOL_MAX", "5"))

    # Supabase Auth (para validar o token JWT do usuário)
    SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
    SUPABASE_PUBLISHABLE_KEY = os.getenv("SUPABASE_PUBLISHABLE_KEY", "")
    # Projetos com "Legacy JWT secret" (HS256): preencha esta variável.
    # Projetos com "JWT Signing Keys" (ES256/RS256): deixe vazio; a API usa
    # as chaves públicas em SUPABASE_URL/auth/v1/.well-known/jwks.json.
    SUPABASE_JWT_SECRET = os.getenv("SUPABASE_JWT_SECRET", "")
    JWT_AUDIENCE = os.getenv("JWT_AUDIENCE", "authenticated")

    # CORS: origens que podem chamar a API pelo navegador (front-end web).
    CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]

    # Paginação das listagens
    DEFAULT_PAGE_SIZE = int(os.getenv("DEFAULT_PAGE_SIZE", "50"))
    MAX_PAGE_SIZE = int(os.getenv("MAX_PAGE_SIZE", "200"))

    @classmethod
    def validate(cls) -> list[str]:
        """Retorna a lista de variáveis obrigatórias que estão faltando."""
        missing = []
        if not cls.DATABASE_URL:
            missing.append("DATABASE_URL")
        if not cls.SUPABASE_JWT_SECRET and not cls.SUPABASE_URL:
            missing.append("SUPABASE_URL (ou SUPABASE_JWT_SECRET)")
        return missing
