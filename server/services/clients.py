# Клиенты внешнего API и их ключи.

import hashlib
import secrets
import time
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from contracts.schemas import ApiKeyInfo, Client, CreatedApiKey
from core.config import DATABASE_URL

DEMO_ID = "demo"
DEMO_NAME = "Демонстрация"


def _connect():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def ensure_tables() -> None:
    statements = (
        """
        CREATE TABLE IF NOT EXISTS clients (
            client_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            created_at DOUBLE PRECISION NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS api_keys (
            key_id TEXT PRIMARY KEY,
            client_id TEXT NOT NULL REFERENCES clients (client_id) ON DELETE CASCADE,
            environment TEXT NOT NULL,
            name TEXT NOT NULL DEFAULT '',
            key_prefix TEXT NOT NULL,
            key_hash TEXT NOT NULL UNIQUE,
            created_at DOUBLE PRECISION NOT NULL,
            revoked_at DOUBLE PRECISION NOT NULL DEFAULT 0
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_api_keys_client ON api_keys (client_id)",
        "CREATE INDEX IF NOT EXISTS idx_api_keys_hash ON api_keys (key_hash)",
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'clients' AND column_name = 'disabled_at'
            ) THEN
                ALTER TABLE clients ADD COLUMN disabled_at DOUBLE PRECISION NOT NULL DEFAULT 0;
            END IF;
        END $$
        """,
    )
    with _connect() as conn:
        for statement in statements:
            conn.execute(statement)
        conn.execute(
            """
            INSERT INTO clients (client_id, name, created_at, disabled_at)
            VALUES (%s, %s, 0, 0)
            ON CONFLICT (client_id) DO NOTHING
            """,
            (DEMO_ID, DEMO_NAME),
        )
        conn.execute(
            "UPDATE sessions SET client_id = %s WHERE client_id = ''",
            (DEMO_ID,),
        )


def list_clients() -> list[Client]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT client_id, name, created_at, disabled_at FROM clients ORDER BY created_at DESC"
        ).fetchall()
    return [Client(**row) for row in rows]


def create_client(name: str) -> Client:
    text = name.strip()
    if not text:
        raise ValueError("Нужно имя клиента")
    client = Client(client_id=uuid4().hex, name=text, created_at=time.time())
    with _connect() as conn:
        conn.execute(
            "INSERT INTO clients (client_id, name, created_at) VALUES (%s, %s, %s)",
            (client.client_id, client.name, client.created_at),
        )
    return client


def get_client(client_id: str) -> Client | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT client_id, name, created_at, disabled_at FROM clients WHERE client_id = %s",
            (client_id,),
        ).fetchone()
    return Client(**row) if row else None


def list_keys(client_id: str) -> list[ApiKeyInfo]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT key_id, client_id, name, key_prefix, created_at, revoked_at
            FROM api_keys
            WHERE client_id = %s
            ORDER BY created_at DESC
            """,
            (client_id,),
        ).fetchall()
    return [ApiKeyInfo(**row) for row in rows]


def set_enabled(client_id: str, enabled: bool) -> bool:
    """Отключить или вернуть клиента. False, если такого нет."""
    if client_id == DEMO_ID and not enabled:
        raise ValueError("Демонстрацию нельзя отключить")
    with _connect() as conn:
        updated = conn.execute(
            "UPDATE clients SET disabled_at = %s WHERE client_id = %s",
            (0 if enabled else time.time(), client_id),
        ).rowcount
    return bool(updated)


def create_key(client_id: str, name: str = "") -> CreatedApiKey:
    client = get_client(client_id)
    if client is None:
        raise ValueError("Клиент не найден")
    if client.client_id == DEMO_ID:
        raise ValueError("Для демонстрации ключ не выпускается")
    if client.disabled_at:
        raise ValueError("Клиент отключён")
    raw = f"ak_{secrets.token_hex(24)}"
    prefix = raw[:12]
    info = CreatedApiKey(
        key_id=uuid4().hex,
        client_id=client_id,
        name=name.strip(),
        key_prefix=prefix,
        created_at=time.time(),
        revoked_at=0,
        api_key=raw,
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO api_keys
            (key_id, client_id, environment, name, key_prefix, key_hash, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                info.key_id,
                info.client_id,
                "",
                info.name,
                info.key_prefix,
                _hash(raw),
                info.created_at,
            ),
        )
    return info


def revoke_key(key_id: str) -> bool:
    with _connect() as conn:
        updated = conn.execute(
            """
            UPDATE api_keys
            SET revoked_at = %s
            WHERE key_id = %s AND revoked_at = 0
            """,
            (time.time(), key_id),
        ).rowcount
    return bool(updated)


# Секунды сессий клиента: закрытые до конца, активные до текущего момента.
_PROCESSED = """
COALESCE(SUM(
    CASE
        WHEN s.finished_at > s.created_at THEN s.finished_at - s.created_at
        ELSE EXTRACT(EPOCH FROM clock_timestamp()) - s.created_at
    END
), 0)
"""


def usage() -> list[dict]:
    """Обработанные секунды по каждому клиенту."""
    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT
                c.client_id,
                (
                    SELECT {_PROCESSED} FROM sessions s
                    WHERE s.client_id = c.client_id
                ) AS seconds
            FROM clients c
            """
        ).fetchall()
    return [dict(row) for row in rows]


def resolve(raw_key: str) -> dict | None:
    """По сырому ключу: client_id и key_id. None, если нет или отозван."""
    if not raw_key:
        return None
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT k.key_id, k.client_id
            FROM api_keys k
            JOIN clients c ON c.client_id = k.client_id
            WHERE k.key_hash = %s AND k.revoked_at = 0 AND c.disabled_at = 0
            """,
            (_hash(raw_key.strip()),),
        ).fetchone()
    return dict(row) if row else None
