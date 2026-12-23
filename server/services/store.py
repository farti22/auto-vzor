# Сессии, события, настройки и метрики в PostgreSQL.

import json
import time
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row

from contracts.load import POINTS as LOAD_POINTS
from contracts.metrics import BUCKETS, quantile
from contracts.schemas import Event, RegisterStream, Session
from contracts.settings import (
    DEBUG,
    PARAM_BY_KEY,
    PARAMS,
    TYPE_NAMES,
    read_values,
    validate_update,
)
from core.config import DATABASE_URL, DEV
from services import outputs

METRICS_TTL_S = 24 * 3600


def with_urls(session: Session) -> Session:
    session.output_rtsp = outputs.public_rtsp(session.session_id)
    session.output_webrtc = outputs.public_webrtc(session.session_id)
    return session


def _connect():
    return psycopg.connect(DATABASE_URL, row_factory=dict_row)


def _executemany(conn, query: str, params) -> None:
    # У Connection psycopg3 нет executemany, только у курсора.
    with conn.cursor() as cur:
        cur.executemany(query, params)


def init() -> None:
    statements = (
        """
        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            source TEXT,
            video TEXT,
            rtsp_url TEXT,
            car_id TEXT,
            client_id TEXT NOT NULL DEFAULT '',
            model TEXT,
            created_at DOUBLE PRECISION,
            finished_at DOUBLE PRECISION DEFAULT 0
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS events (
            id BIGSERIAL PRIMARY KEY,
            session_id TEXT,
            car_id TEXT NOT NULL DEFAULT '',
            frame_id INTEGER,
            timestamp DOUBLE PRECISION,
            type TEXT,
            track_id INTEGER,
            message TEXT
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            updated_at DOUBLE PRECISION
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS metrics (
            id BIGSERIAL PRIMARY KEY,
            service TEXT NOT NULL,
            point TEXT NOT NULL,
            ts DOUBLE PRECISION NOT NULL,
            n INTEGER NOT NULL,
            sum DOUBLE PRECISION NOT NULL,
            max DOUBLE PRECISION NOT NULL,
            counts TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_metrics_ts ON metrics (ts)",
        # Старые БД без колонки: безопасное добавление.
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'sessions' AND column_name = 'client_id'
            ) THEN
                ALTER TABLE sessions ADD COLUMN client_id TEXT NOT NULL DEFAULT '';
            END IF;
        END $$
        """,
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name = 'events' AND column_name = 'car_id'
            ) THEN
                ALTER TABLE events ADD COLUMN car_id TEXT NOT NULL DEFAULT '';
            END IF;
        END $$
        """,
        """
        UPDATE events e
        SET car_id = COALESCE(s.car_id, '')
        FROM sessions s
        WHERE e.session_id = s.session_id AND e.car_id = ''
        """,
    )
    with _connect() as conn:
        for statement in statements:
            conn.execute(statement)
    from services import clients

    clients.ensure_tables()


def add_session(stream: RegisterStream, model: str, client_id: str = "") -> Session:
    session = Session(
        session_id=uuid4().hex,
        source=stream.source,
        video=stream.video,
        rtsp_url=stream.rtsp_url,
        car_id=stream.car_id,
        client_id=client_id,
        model=model,
        created_at=time.time(),
    )
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO sessions
            (session_id, source, video, rtsp_url, car_id, client_id, model, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                session.session_id,
                session.source,
                session.video,
                session.rtsp_url,
                session.car_id,
                session.client_id,
                session.model,
                session.created_at,
            ),
        )
    return with_urls(session)


def list_sessions(
    active_only: bool = True,
    client_id: str | None = None,
    car_id: str | None = None,
) -> list[Session]:
    clauses: list[str] = []
    args: list[object] = []
    if active_only:
        clauses.append("finished_at = 0")
    if client_id is not None:
        clauses.append("client_id = %s")
        args.append(client_id)
    if car_id is not None:
        clauses.append("car_id = %s")
        args.append(car_id)
    query = "SELECT * FROM sessions"
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at DESC"
    with _connect() as conn:
        rows = conn.execute(query, args).fetchall()
    return [with_urls(Session(**row)) for row in rows]


def get_session(session_id: str) -> Session | None:
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM sessions WHERE session_id = %s",
            (session_id,),
        ).fetchone()
    return with_urls(Session(**row)) if row else None


def delete_session(session_id: str) -> bool:
    with _connect() as conn:
        deleted = conn.execute(
            "DELETE FROM sessions WHERE session_id = %s",
            (session_id,),
        ).rowcount
        conn.execute("DELETE FROM events WHERE session_id = %s", (session_id,))
    return bool(deleted)


def mark_done(session_id: str) -> None:
    with _connect() as conn:
        conn.execute(
            """
            UPDATE sessions
            SET finished_at = %s
            WHERE session_id = %s AND finished_at = 0
            """,
            (time.time(), session_id),
        )


def add_events(events: list[Event]) -> list[Event]:
    if not events:
        return []
    session = get_session(events[0].session_id)
    car_id = session.car_id if session else ""
    stamped = [event.model_copy(update={"car_id": car_id}) for event in events]
    with _connect() as conn:
        _executemany(
            conn,
            """
            INSERT INTO events
            (session_id, car_id, frame_id, timestamp, type, track_id, message)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            [
                (
                    event.session_id,
                    event.car_id,
                    event.frame_id,
                    event.timestamp,
                    event.type,
                    event.track_id,
                    event.message,
                )
                for event in stamped
            ],
        )
    return stamped


def list_events(
    session_id: str | None = None,
    since: float = 0,
    car_id: str | None = None,
    client_id: str | None = None,
) -> list[Event]:
    clauses = ["e.timestamp > %s"]
    args: list[object] = [since]
    join = ""
    if client_id is not None:
        join = " JOIN sessions s ON s.session_id = e.session_id"
        clauses.append("s.client_id = %s")
        args.append(client_id)
    if session_id:
        clauses.append("e.session_id = %s")
        args.append(session_id)
    if car_id is not None:
        clauses.append("e.car_id = %s")
        args.append(car_id)
    with _connect() as conn:
        rows = conn.execute(
            f"""
            SELECT e.session_id, e.car_id, e.frame_id, e.timestamp, e.type, e.track_id, e.message
            FROM events e
            {join}
            WHERE {" AND ".join(clauses)}
            ORDER BY e.timestamp
            """,
            args,
        ).fetchall()
    return [Event(**row) for row in rows]


def settings_items() -> list[dict]:
    """Реестр параметров с текущими значениями. Для авто-формы в UI."""
    values = read_values(DATABASE_URL)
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
        if DEV or param.key not in DEBUG
    ]


def save_settings(payload: dict) -> None:
    """Валидирует и сохраняет значения настроек. ValueError: отклонить запрос."""
    values = validate_update(payload)
    now = time.time()
    with _connect() as conn:
        _executemany(
            conn,
            """
            INSERT INTO settings (key, value, updated_at) VALUES (%s, %s, %s)
            ON CONFLICT (key) DO UPDATE
            SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at
            """,
            [(key, str(value), now) for key, value in values.items()],
        )


def reset_settings(keys: list[str] | None = None) -> None:
    """Откат к дефолтам: без keys чистит все перекрытия, с keys только их."""
    with _connect() as conn:
        if keys is None:
            conn.execute("DELETE FROM settings")
            return
        unknown = sorted(set(keys) - set(PARAM_BY_KEY))
        if unknown:
            raise ValueError(f"неизвестные ключи: {', '.join(unknown)}")
        _executemany(conn, "DELETE FROM settings WHERE key = %s", [(key,) for key in keys])


def add_metrics(service: str, points: list[dict]) -> None:
    """Окна гистограмм одним пакетом. Записи старше суток стираем."""
    if not points:
        return
    now = time.time()
    with _connect() as conn:
        _executemany(
            conn,
            """
            INSERT INTO metrics (service, point, ts, n, sum, max, counts)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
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
        conn.execute("DELETE FROM metrics WHERE ts < %s", (now - METRICS_TTL_S,))


def export_metrics(service: str, points: list[dict]) -> None:
    """Exporter для Meter-ов самого server: сразу в Postgres, без HTTP."""
    add_metrics(service, points)


def list_metrics(minutes: int = 10) -> dict:
    """Сумма корзин за последние minutes минут: среднее, перцентили и доли корзин."""
    since = time.time() - minutes * 60
    width = len(BUCKETS) + 1
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT service, point, ts, n, sum, max, counts
            FROM metrics
            WHERE ts >= %s
            ORDER BY ts
            """,
            (since,),
        ).fetchall()
    folded: dict[tuple[str, str], dict] = {}
    load: dict[tuple[str, str], dict] = {}
    series: dict[tuple[float, str], dict] = {}
    for row in rows:
        if row["point"] in LOAD_POINTS:
            key = (row["service"], row["point"])
            slot = load.get(key)
            if slot is None:
                load[key] = {"n": row["n"], "sum": row["sum"], "max": row["max"]}
            else:
                slot["n"] += row["n"]
                slot["sum"] += row["sum"]
                slot["max"] = max(slot["max"], row["max"])
            item = series.setdefault(
                (row["ts"], row["service"]),
                {"ts": row["ts"], "service": row["service"]},
            )
            item[row["point"]] = row["sum"] / row["n"]
            continue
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
    resources = []
    for service in sorted({item[0] for item in load}):
        row = {"service": service}
        for point in LOAD_POINTS:
            slot = load.get((service, point))
            if slot is None or not slot["n"]:
                continue
            row[point] = slot["sum"] / slot["n"]
            row[f"{point}_max"] = slot["max"]
        resources.append(row)
    return {
        "edges": list(BUCKETS),
        "stages": stages,
        "resources": resources,
        "resource_series": list(series.values()),
    }
