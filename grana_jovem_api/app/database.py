"""Conexão com o PostgreSQL (Supabase) e execução de consultas como o usuário logado.

Cada requisição roda em uma transação própria, com o papel `authenticated` e
as claims do JWT do usuário. Assim o banco aplica as políticas RLS e a função
auth.uid() funciona dentro das stored procedures, igual ao app Flutter.
"""

import json
from contextlib import contextmanager
from typing import Iterator

from psycopg import Cursor, sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from config import Config

_pool: ConnectionPool | None = None


def init_pool() -> None:
    global _pool
    if _pool is not None:
        return
    _pool = ConnectionPool(
        conninfo=Config.DATABASE_URL,
        min_size=Config.DB_POOL_MIN,
        max_size=Config.DB_POOL_MAX,
        # prepare_threshold=None: necessário no "Transaction pooler" do Supabase.
        kwargs={"row_factory": dict_row, "prepare_threshold": None},
        open=False,
    )
    _pool.open(wait=False)


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def _get_pool() -> ConnectionPool:
    if _pool is None:
        init_pool()
    return _pool


@contextmanager
def user_cursor(claims: dict) -> Iterator[Cursor]:
    """Abre uma transação como o usuário dono do token.

    Commit automático ao final do bloco; rollback se ocorrer exceção.
    """
    with _get_pool().connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "select set_config('request.jwt.claims', %s, true),"
                "       set_config('role', 'authenticated', true)",
                (json.dumps(claims),),
            )
            yield cur


@contextmanager
def system_cursor() -> Iterator[Cursor]:
    """Cursor sem usuário (só para o health check)."""
    with _get_pool().connection() as conn:
        with conn.cursor() as cur:
            yield cur


# ---------------------------------------------------------------------------
# Funções genéricas de CRUD (usadas pelas rotas de transactions e bills)
# ---------------------------------------------------------------------------

def _adapt(value):
    """Dicionários e listas Python viram JSONB no PostgreSQL."""
    return Jsonb(value) if isinstance(value, (dict, list)) else value


def _columns(columns: list[str]) -> sql.Composable:
    return sql.SQL(", ").join(sql.Identifier(c) for c in columns)


def select_rows(cur: Cursor, table: str, columns: list[str], filters: list[tuple[str, object]],
                order_by: str, limit: int, offset: int) -> list[dict]:
    """SELECT com filtros. `filters` é uma lista de (trecho_sql, valor)."""
    where = sql.SQL(" and ").join(sql.SQL(f) for f, _ in filters) if filters else sql.SQL("true")
    query = sql.SQL("select {cols} from {table} where {where} order by {order} limit %s offset %s").format(
        cols=_columns(columns),
        table=sql.Identifier("public", table),
        where=where,
        order=sql.SQL(order_by),
    )
    cur.execute(query, [_adapt(v) for _, v in filters] + [limit, offset])
    return cur.fetchall()


def select_by_id(cur: Cursor, table: str, columns: list[str], row_id, user_id: str) -> dict | None:
    query = sql.SQL("select {cols} from {table} where id = %s and user_id = %s").format(
        cols=_columns(columns), table=sql.Identifier("public", table)
    )
    cur.execute(query, (row_id, user_id))
    return cur.fetchone()


def insert_row(cur: Cursor, table: str, columns: list[str], data: dict) -> dict:
    keys = list(data)
    query = sql.SQL("insert into {table} ({keys}) values ({vals}) returning {cols}").format(
        table=sql.Identifier("public", table),
        keys=_columns(keys),
        vals=sql.SQL(", ").join(sql.Placeholder() for _ in keys),
        cols=_columns(columns),
    )
    cur.execute(query, [_adapt(data[k]) for k in keys])
    return cur.fetchone()


def update_row(cur: Cursor, table: str, columns: list[str], row_id, user_id: str, data: dict) -> dict | None:
    keys = list(data)
    query = sql.SQL("update {table} set {sets} where id = %s and user_id = %s returning {cols}").format(
        table=sql.Identifier("public", table),
        sets=sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in keys),
        cols=_columns(columns),
    )
    cur.execute(query, [_adapt(data[k]) for k in keys] + [row_id, user_id])
    return cur.fetchone()


def delete_row(cur: Cursor, table: str, row_id, user_id: str) -> bool:
    query = sql.SQL("delete from {table} where id = %s and user_id = %s returning id").format(
        table=sql.Identifier("public", table)
    )
    cur.execute(query, (row_id, user_id))
    return cur.fetchone() is not None
