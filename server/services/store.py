# Сессии и события в SQLite (пока, мб постгря потом).

import json
import sqlite3
import time
from uuid import uuid4

from contracts.metrics import BUCKETS, quantile
from contracts.schemas import Event, RegisterStream, Session
from contracts.settings import PARAM_BY_KEY, PARAMS, TYPE_NAMES, read_values, validate_update
from core.config import DB_PATH
from services import outputs


def with_urls(session: Session) -> Session:
    session.output_rtsp = outputs.public_rtsp(session.session_id)
    session.output_hls = outputs.public_hls(session.session_id)
    session.output_webrtc = outputs.public_webrtc(session.session_id)
    return session


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.row_factory = sqlite3.Row
    return conn


def init() -> None:
    with _connect() as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(metrics)")}
        if columns and "counts" not in columns:
            conn.execute("DROP TABLE metrics")
        conn.execute("DROP TABLE IF EXISTS metric_samples")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                source TEXT,
                video TEXT,
                rtsp_url TEXT,
                car_id TEXT,
                model TEXT,
                created_at REAL,
                finished_at REAL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY,
                session_id TEXT,
                frame_id INTEGER,
                timestamp REAL,
                type TEXT,
                track_id INTEGER,
                message TEXT
            );
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at REAL
            );
            CREATE TABLE IF NOT EXISTS metrics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                service TEXT NOT NULL,
                point TEXT NOT NULL,
                ts REAL NOT NULL,
                n INTEGER NOT NULL,
                sum REAL NOT NULL,
                max REAL NOT NULL,
                counts TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_metrics_ts ON metrics (ts);
            """
        )


def add_session(stream: RegisterStream, model: str) -> Session:
    session = Session(
        session_id=uuid4().hex,
        source=stream.source,
        video=stream.video,
        rtsp_url=stream.rtsp_url,
        car_id=stream.car_id,
        model=model,
        created_at=time.time(),
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO sessions
            (session_id, source, video, rtsp_url, car_id, model, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                session.session_id,
                session.source,
                session.video,
                session.rtsp_url,
                session.car_id,
                session.model,
                session.created_at,
            ),
        )
    return with_urls(session)


def list_sessions(active_only: bool = True) -> list[Session]:
    query = "SELECT * FROM sessions"
    if active_only:
        query += " WHERE finished_at = 0"
    query += " ORDER BY created_at DESC"
    with _connect() as conn:
        rows = conn.execute(query).fetchall()
    return [with_urls(Session(**dict(row))) for row in rows]


def get_session(session_id: str) -> Session | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
    return with_urls(Session(**dict(row))) if row else None


def delete_session(session_id: str) -> bool:
    with _connect() as conn:
        deleted = conn.execute(
            "DELETE FROM sessions WHERE session_id = ?",
            (session_id,),
        ).rowcount
        conn.execute("DELETE FROM events WHERE session_id = ?", (session_id,))
    return deleted > 0


def mark_done(session_id: str) -> None:
    with _connect() as conn:
        conn.execute(
            "UPDATE sessions SET finished_at = ? WHERE session_id = ? AND finished_at = 0",
            (time.time(), session_id),
        )


def add_events(events: list[Event]) -> None:
    with _connect() as conn:
        conn.executemany(
            """
            INSERT INTO events
            (session_id, frame_id, timestamp, type, track_id, message)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    event.session_id,
                    event.frame_id,
                    event.timestamp,
                    event.type,
                    event.track_id,
                    event.message,
                )
                for event in events
            ],
        )


def list_events(session_id: str, since: float = 0) -> list[Event]:
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT session_id, frame_id, timestamp, type, track_id, message
            FROM events
            WHERE session_id = ? AND timestamp > ?
            ORDER BY timestamp
            """,
            (session_id, since),
        ).fetchall()
    return [Event(**dict(row)) for row in rows]


def settings_items() -> list[dict]:
    """Реестр параметров с текущими значениями. Для авто-формы в UI."""
    values = read_values(DB_PATH)
    return [
        {
            "key": param.key,
            "ru_name": param.ru_name,
            "description": param.description,
            "type": TYPE_NAMES[param.type],
            "min": param.min,
            "max": param.max,
            "group": param.group,
            "default": param.default,
            "current": values[param.key],
        }
        for param in PARAMS
    ]


def save_settings(payload: dict) -> None:
    """Валидирует и сохраняет значения настроек. ValueError: отклонить запрос."""
    values = validate_update(payload)
    now = time.time()
    with _connect() as conn:
        conn.executemany(
            """
            INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
            """,
            [(key, str(value), now) for key, value in values.items()],
        )


def reset_settings(keys: list[str] | None = None) -> None:
    """Откат к дефолтам: без keys чистит все перекрытия, с keys только их."""
    with _connect() as conn:
        if keys is None:
            conn.execute("DELETE FROM settings")
        else:
            unknown = sorted(set(keys) - set(PARAM_BY_KEY))
            if unknown:
                raise ValueError(f"неизвестные ключи: {', '.join(unknown)}")
            conn.executemany("DELETE FROM settings WHERE key = ?", [(key,) for key in keys])


METRICS_TTL_S = 24 * 3600


def add_metrics(service: str, points: list[dict]) -> None:
    """Окна гистограмм одним пакетом. Записи старше суток стираем."""
    if not points:
        return
    now = time.time()
    with _connect() as conn:
        conn.executemany(
            """
            INSERT INTO metrics (service, point, ts, n, sum, max, counts)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    service,
                    item["point"],
                    now,
                    item["n"],
                    item["sum"],
                    item["max"],
                    json.dumps(item["counts"]),
                )
                for item in points
            ],
        )
        conn.execute("DELETE FROM metrics WHERE ts < ?", (now - METRICS_TTL_S,))


def export_metrics(service: str, points: list[dict]) -> None:
    """Exporter для Meter-ов самого server: сразу в SQLite, без HTTP."""
    add_metrics(service, points)


def list_metrics(minutes: int = 10) -> dict:
    """Сумма корзин за последние minutes минут: среднее, перцентили и доли корзин."""
    since = time.time() - minutes * 60
    width = len(BUCKETS) + 1
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT service, point, n, sum, max, counts
            FROM metrics
            WHERE ts >= ?
            """,
            (since,),
        ).fetchall()
    folded: dict[tuple[str, str], dict] = {}
    for row in rows:
        key = (row["service"], row["point"])
        slot = folded.get(key)
        counts = json.loads(row["counts"])
        if slot is None:
            folded[key] = {
                "n": row["n"],
                "sum": row["sum"],
                "max": row["max"],
                "counts": counts + [0] * (width - len(counts)),
            }
            continue
        slot["n"] += row["n"]
        slot["sum"] += row["sum"]
        slot["max"] = max(slot["max"], row["max"])
        for index, count in enumerate(counts):
            slot["counts"][index] += count
    stages = [
        {
            "service": service,
            "point": point,
            "n": slot["n"],
            "avg": slot["sum"] / slot["n"],
            "p50": quantile(slot["counts"], 0.50),
            "p95": quantile(slot["counts"], 0.95),
            "max": slot["max"],
            "counts": slot["counts"],
        }
        for (service, point), slot in folded.items()
        if slot["n"]
    ]
    return {"edges": list(BUCKETS), "stages": stages}
