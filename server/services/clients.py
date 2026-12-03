# Клиенты-интеграторы и их API-ключи (test/prod).

import hashlib
import secrets
import time
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from contracts.schemas import ApiKeyInfo, Client, CreatedApiKey, Environment
from core.config import DATABASE_URL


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
    )
    with _connect() as conn:
        for statement in statements:
            conn.execute(statement)


def list_clients() -> list[Client]:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT client_id, name, created_at FROM clients ORDER BY created_at DESC"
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
            "SELECT client_id, name, created_at FROM clients WHERE client_id = %s",
            (client_id,),
        ).fetchone()
    return Client(**row) if row else None


def list_keys(client_id: str) -> list[ApiKeyInfo]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT key_id, client_id, environment, name, key_prefix, created_at, revoked_at
            FROM api_keys
            WHERE client_id = %s
            ORDER BY created_at DESC
            """,
            (client_id,),
        ).fetchall()
    return [ApiKeyInfo(**row) for row in rows]


def create_key(client_id: str, environment: Environment, name: str = "") -> CreatedApiKey:
    if get_client(client_id) is None:
        raise ValueError("Клиент не найден")
    if environment not in ("test", "prod"):
        raise ValueError("environment: test или prod")
    tag = "live" if environment == "prod" else "test"
    raw = f"ak_{tag}_{secrets.token_hex(24)}"
    prefix = raw[:12]
    info = CreatedApiKey(
        key_id=uuid4().hex,
        client_id=client_id,
        environment=environment,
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
                info.environment,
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


def resolve(raw_key: str) -> dict | None:
    """По сырому ключу: client_id, environment, key_id. None, если нет или отозван."""
    if not raw_key:
        return None
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT key_id, client_id, environment
            FROM api_keys
            WHERE key_hash = %s AND revoked_at = 0
            """,
            (_hash(raw_key.strip()),),
        ).fetchone()
    return dict(row) if row else None
