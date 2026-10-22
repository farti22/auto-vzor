from fastapi import FastAPI

from contracts.schemas import DetectionResult, Event

app = FastAPI(title="analyzer")

events: list[Event] = []


@app.get("/health")
def health() -> dict:
    """Проверить, что сервис запущен."""
    return {"status": "ok"}


@app.post("/frames")
def analyze(result: DetectionResult) -> list[Event]:
    """Решить по найденным объектам, надо ли предупредить водителя."""
    new_events: list[Event] = []
    events.extend(new_events)
    return new_events


@app.get("/events")
def list_events(session_id: str) -> list[Event]:
    """Показать все предупреждения за поездку."""
    return [e for e in events if e.session_id == session_id]
