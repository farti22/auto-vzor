# HLS-плеер для потока {session_id}_out (рамки уже на server).


def html(hls_url: str) -> str:
    return f"""
<video id="live" controls autoplay muted playsinline style="width:100%;max-height:420px;background:#000"></video>
<script src="https://cdn.jsdelivr.net/npm/hls.js@1.5.17"></script>
<script>
const src = {hls_url!r};
const video = document.getElementById("live");
if (window.Hls && Hls.isSupported()) {{
  const hls = new Hls({{ liveSyncDurationCount: 6 }});
  hls.loadSource(src);
  hls.attachMedia(video);
  hls.on(Hls.Events.MANIFEST_PARSED, () => {{
    const pos = hls.liveSyncPosition;
    if (pos > 8) video.currentTime = pos - 8;
  }});
}} else {{
  video.src = src;
}}
</script>
"""
