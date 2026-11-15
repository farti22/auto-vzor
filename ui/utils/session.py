# Подпись сессии: машина, короткий id, источник, модель.


def session_label(session: dict, kind: str = "") -> str:
    car = session.get("car_id") or "без машины"
    parts = [car, session["session_id"][:8], session["source"], session["model"]]
    if kind:
        parts.append(kind)
    return " · ".join(parts)
