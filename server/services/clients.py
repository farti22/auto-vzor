# Клиенты внешнего API и их ключи.

import hashlib
import secrets
import time
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from contracts.schemas import ApiKeyInfo, Client, CreatedApiKey
from core.config import DATABASE_URL, DEMO_API_KEY, DEV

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
            name TEXT NOT NULL DEFAULT '',
            key_prefix TEXT NOT NULL,
            key_hash TEXT NOT NULL UNIQUE,
            created_at DOUBLE PRECISION NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_api_keys_client ON api_keys (client_id)",
        "ALTER TABLE api_keys DROP COLUMN IF EXISTS environment",
        "DROP INDEX IF EXISTS idx_api_keys_hash",
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'api_keys' AND column_name = 'revoked_at'
            ) THEN
                DELETE FROM api_keys WHERE revoked_at <> 0;
            END IF;
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'clients' AND column_name = 'disabled_at'
            ) THEN
                DELETE FROM clients WHERE disabled_at <> 0 AND client_id <> 'demo';
            END IF;
        END $$
        """,
        "ALTER TABLE api_keys DROP COLUMN IF EXISTS revoked_at",
        "ALTER TABLE clients DROP COLUMN IF EXISTS disabled_at",
    )
    with _connect() as conn:
        for statement in statements:
            conn.execute(statement)
        conn.execute(
            """
            INSERT INTO clients (client_id, name, created_at)
            VALUES (%s, %s, 0)
            ON CONFLICT (client_id) DO NOTHING
            """,
            (DEMO_ID, DEMO_NAME),
        )
        conn.execute(
            "UPDATE sessions SET client_id = %s WHERE client_id = ''",
            (DEMO_ID,),
        )
    if DEV:
        ensure_demo_key()


def ensure_demo_key() -> None:
    """Ключ демо из DEMO_API_KEY. Без него клиентские запросы демо не проходят."""
    if not DEMO_API_KEY:
        raise RuntimeError("Нужен DEMO_API_KEY")
    with _connect() as conn:
        conn.execute("DELETE FROM api_keys WHERE client_id = %s", (DEMO_ID,))
        conn.execute(
            """
            INSERT INTO api_keys
            (key_id, client_id, name, key_prefix, key_hash, created_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                "demo",
                DEMO_ID,
                "demo",
                DEMO_API_KEY[:12],
                _hash(DEMO_API_KEY),
                time.time(),
            ),
        )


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
            SELECT key_id, client_id, name, key_prefix, created_at
            FROM api_keys
            WHERE client_id = %s
            ORDER BY created_at DESC
            """,
            (client_id,),
        ).fetchall()
    return [ApiKeyInfo(**row) for row in rows]


def delete_client(client_id: str) -> bool:
    """Удалить клиента и его ключи. False, если такого нет."""
    if client_id == DEMO_ID:
        raise ValueError("Демонстрацию нельзя удалить")
    with _connect() as conn:
        deleted = conn.execute(
            "DELETE FROM clients WHERE client_id = %s",
            (client_id,),
        ).rowcount
    return bool(deleted)


def create_key(client_id: str, name: str = "") -> CreatedApiKey:
    client = get_client(client_id)
    if client is None:
        raise ValueError("Клиент не найден")
    if client.client_id == DEMO_ID:
        raise ValueError("Для демонстрации ключ не выпускается")
    raw = f"key_{secrets.token_hex(24)}"
    prefix = raw[:12]
    info = CreatedApiKey(
        key_id=uuid4().hex,
        client_id=client_id,
        name=name.strip(),
        key_prefix=prefix,
        created_at=time.time(),
        api_key=raw,
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO api_keys
            (key_id, client_id, name, key_prefix, key_hash, created_at)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                info.key_id,
                info.client_id,
                info.name,
                info.key_prefix,
                _hash(raw),
                info.created_at,
            ),
        )
    return info


def delete_key(key_id: str) -> bool:
    with _connect() as conn:
        row = conn.execute(
            "SELECT client_id FROM api_keys WHERE key_id = %s",
            (key_id,),
        ).fetchone()
        if row is None:
            return False
        if row["client_id"] == DEMO_ID:
            raise ValueError("Ключ демонстрации нельзя удалить")
        deleted = conn.execute("DELETE FROM api_keys WHERE key_id = %s", (key_id,)).rowcount
    return bool(deleted)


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


def car_usage(client_id: str | None = None, car_id: str | None = None) -> list[dict]:
    """Обработанные секунды по машинам. Машина считается внутри своего клиента."""
    clauses: list[str] = []
    args: list[object] = []
    if client_id is not None:
        clauses.append("s.client_id = %s")
        args.append(client_id)
    if car_id is not None:
        clauses.append("s.car_id = %s")
        args.append(car_id)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT s.client_id, s.car_id, {_PROCESSED} AS seconds
            FROM sessions s
            {where}
            GROUP BY s.client_id, s.car_id
            ORDER BY seconds DESC, s.car_id
            """,
            args,
        ).fetchall()
    return [dict(row) for row in rows]


def resolve(raw_key: str) -> dict | None:
    """По сырому ключу: client_id и key_id. None, если ключа нет."""
    if not raw_key:
        return None
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT k.key_id, k.client_id
            FROM api_keys k
            JOIN clients c ON c.client_id = k.client_id
            WHERE k.key_hash = %s
            """,
            (_hash(raw_key.strip()),),
        ).fetchone()
    return dict(row) if row else None
