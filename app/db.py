from __future__ import annotations

import psycopg
from flask import current_app, g
from psycopg.rows import dict_row


def _db_url() -> str:
    url = current_app.config.get("POSTGRES_URL", "").strip()
    if not url:
        raise RuntimeError("POSTGRES_URL is not configured.")
    return url


def get_db() -> psycopg.Connection:
    if "db" not in g:
        g.db = psycopg.connect(_db_url(), row_factory=dict_row, connect_timeout=8)
    return g.db


def close_db(_: object = None) -> None:
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db() -> None:
    db = get_db()
    with db.cursor() as cur:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                name TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email TEXT")
        cur.execute(
            """
            UPDATE users
            SET email = name
            WHERE email IS NULL AND position('@' in name) > 1
            """
        )
        cur.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_lower_unique
            ON users ((LOWER(email)))
            WHERE email IS NOT NULL
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS posts (
                id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_posts_created_at
            ON posts (created_at DESC)
            """
        )
    db.commit()
