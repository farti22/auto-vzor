# WebRTC-плеер для потока {session_id}_out (рамки уже на server).


def webrtc_html(webrtc_url: str, height: int = 430) -> str:
    """Встроенный плеер MediaMTX (WebRTC)."""
    return f"""
<iframe src="{webrtc_url}" style="width:100%;height:{height}px;border:0;background:#000"
        allow="autoplay; fullscreen; camera; microphone"></iframe>
"""
