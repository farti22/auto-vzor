# Память предупреждений. Сейчас список, потом можно заменить мб на SQLite или редиску.

from contracts.schemas import Event

events: list[Event] = []


def add(new_events: list[Event]) -> None:
    events.extend(new_events)


def by_session(session_id: str) -> list[Event]:
    return [event for event in events if event.session_id == session_id]
