# HLS-плеер для потока {session_id}_out (рамки уже на server).


def html(hls_url: str) -> str:
    return f"""
<video id="live" controls autoplay muted playsinline style="width:100%;max-height:420px;background:#000"></video>
<div id="player-err" style="display:none;color:#c62828;font:14px sans-serif;padding:8px 0"></div>
<script src="https://cdn.jsdelivr.net/npm/hls.js@1.5.17"></script>
<script>
const src = {hls_url!r};
const video = document.getElementById("live");
const errBox = document.getElementById("player-err");
function fail(msg) {{ errBox.textContent = msg; errBox.style.display = "block"; }}
if (window.Hls && Hls.isSupported()) {{
  const hls = new Hls({{ liveSyncDurationCount: 6 }});
  hls.loadSource(src);
  hls.attachMedia(video);
  hls.on(Hls.Events.MANIFEST_PARSED, () => {{
    const pos = hls.liveSyncPosition;
    if (pos > 8) video.currentTime = pos - 8;
  }});
  hls.on(Hls.Events.ERROR, (_event, data) => {{
    if (!data.fatal) return;
    if (data.type === Hls.ErrorTypes.NETWORK_ERROR) {{
      // Поток ещё не опубликован или пропал.
      errBox.style.display = "none";
      setTimeout(() => hls.startLoad(), 2000);
    }} else {{
      fail("Поток недоступен: " + src);
    }}
  }});
}} else if (video.canPlayType("application/vnd.apple.mpegurl")) {{
  video.src = src;
}} else {{
  fail("hls.js не загрузился с CDN (нет интернета?). Откройте поток во внешнем плеере: " + src);
}}
</script>
"""


def webrtc_html(webrtc_url: str) -> str:
    """Встроенный плеер MediaMTX (WebRTC, задержка ~0.3-0.5 с)."""
    return f"""
<iframe src="{webrtc_url}" style="width:100%;height:430px;border:0;background:#000"
        allow="autoplay; fullscreen; camera; microphone"></iframe>
"""
