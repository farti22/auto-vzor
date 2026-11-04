# Куда клиент смотрит готовое видео: путь {session_id}_out в MediaMTX.

from core.config import (
    MEDIAMTX_HLS_PUBLIC,
    MEDIAMTX_RTSP,
    MEDIAMTX_RTSP_PUBLIC,
    MEDIAMTX_WEBRTC_PUBLIC,
)


def path(session_id: str) -> str:
    return f"{session_id}_out"


def publish_url(session_id: str) -> str:
    return f"{MEDIAMTX_RTSP.rstrip('/')}/{path(session_id)}"


def public_rtsp(session_id: str) -> str:
    return f"{MEDIAMTX_RTSP_PUBLIC.rstrip('/')}/{path(session_id)}"


def public_hls(session_id: str) -> str:
    return f"{MEDIAMTX_HLS_PUBLIC.rstrip('/')}/{path(session_id)}/index.m3u8"


def public_webrtc(session_id: str) -> str:
    return f"{MEDIAMTX_WEBRTC_PUBLIC.rstrip('/')}/{path(session_id)}"
