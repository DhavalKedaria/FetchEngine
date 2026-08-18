"""PostgreSQL connection pool and schema management."""

from __future__ import annotations

import psycopg2
import psycopg2.pool
from psycopg2.extras import RealDictCursor

import config

_pool: psycopg2.pool.ThreadedConnectionPool | None = None


def get_pool() -> psycopg2.pool.ThreadedConnectionPool:
    """Lazy-init a threaded connection pool (safe for Flask's threaded server)."""
    global _pool
    if _pool is None:
        _pool = psycopg2.pool.ThreadedConnectionPool(
            minconn=1,
            maxconn=10,
            host=config.PG_HOST,
            port=config.PG_PORT,
            user=config.PG_USER,
            password=config.PG_PASSWORD,
            dbname=config.PG_DATABASE,
        )
    return _pool


def get_conn():
    """Return a connection from the pool (caller must close/return)."""
    return get_pool().getconn()


def put_conn(conn):
    """Return a connection to the pool."""
    if conn is not None:
        _pool.putconn(conn)


def execute(sql: str, params: tuple | None = None, *, fetch: bool = False, fetchone: bool = False, dict_cursor: bool = True):
    """Execute SQL and optionally return rows.  Handles connection lifecycle."""
    conn = get_conn()
    try:
        cur_factory = RealDictCursor if dict_cursor else None
        with conn.cursor(cursor_factory=cur_factory) as cur:
            cur.execute(sql, params)
            if fetch:
                return cur.fetchall()
            if fetchone:
                return cur.fetchone()
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        put_conn(conn)


# ── Schema ────────────────────────────────────────────────

SCHEMA_SQL = """
-- Users table (approved accounts that can log in)
CREATE TABLE IF NOT EXISTS users (
    id            SERIAL PRIMARY KEY,
    username      VARCHAR(150) UNIQUE NOT NULL,
    email         VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    is_admin      BOOLEAN DEFAULT FALSE,
    is_active     BOOLEAN DEFAULT TRUE,
    created_at    TIMESTAMPTZ DEFAULT NOW()
);

-- Pending registration requests
CREATE TABLE IF NOT EXISTS pending_registrations (
    id            SERIAL PRIMARY KEY,
    username      VARCHAR(150) UNIQUE NOT NULL,
    email         VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    status        VARCHAR(20) DEFAULT 'pending',   -- pending | approved | rejected
    requested_at  TIMESTAMPTZ DEFAULT NOW(),
    reviewed_at   TIMESTAMPTZ
);

-- SMTP configuration (persisted in DB so you can change it from the admin panel)
CREATE TABLE IF NOT EXISTS smtp_config (
    id          SERIAL PRIMARY KEY,
    server      VARCHAR(255) NOT NULL DEFAULT 'smtp.gmail.com',
    port        INTEGER NOT NULL DEFAULT 587,
    use_tls     BOOLEAN DEFAULT TRUE,
    username    VARCHAR(255) NOT NULL DEFAULT '',
    password    VARCHAR(255) NOT NULL DEFAULT '',
    from_email  VARCHAR(255) NOT NULL DEFAULT ''
);
"""


def init_schema():
    """Create tables if they don't exist."""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)
            conn.commit()
    finally:
        put_conn(conn)
