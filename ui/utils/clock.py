from datetime import datetime, timedelta, timezone

MINSK = timezone(timedelta(hours=3))


def format_ts(ts, pattern: str) -> str:
    if not ts:
        return ""
    try:
        return datetime.fromtimestamp(float(ts), tz=MINSK).strftime(pattern)
    except (TypeError, ValueError, OSError):
        return ""
