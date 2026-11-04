# Сессии и события в SQLite (пока, мб постгря потом).

import sqlite3
import time
from uuid import uuid4

from contracts.schemas import Event, RegisterStream, Session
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
    conn.row_factory = sqlite3.Row
    return conn


def init() -> None:
    with _connect() as conn:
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
