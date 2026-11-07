# Плеер архива: <video> + таймлайн с цветными метками событий.
# Клик по метке или строке списка — переход к моменту в видео.
# Шаблон обычная строка (не f-string): подстановки через .replace, в JS/CSS
# фигурные скобки одинарные.

import json

_COLORS = {
    "attention": "#f9a825",
    "approaching": "#ef6c00",
    "collision_risk": "#c62828",
    "sudden_appearance": "#6a1b9a",
    "hard_brake": "#ad1457",
    "drift": "#1565c0",
}

_PAGE = """<!doctype html><meta charset="utf-8">
<style>
body { font-family: sans-serif; margin: 0; }
#v { width: 100%; max-height: 380px; background: #000; }
#tl { position: relative; height: 26px; background: #eceff1; border-radius: 4px; margin: 6px 0; }
.mark { position: absolute; top: 0; bottom: 0; width: 5px; cursor: pointer; border-radius: 1px; }
.mark:hover { outline: 2px solid #263238; }
#info { font-size: 14px; min-height: 20px; padding: 2px 0; }
#list { max-height: 140px; overflow-y: auto; border-top: 1px solid #eceff1; }
.ev { padding: 2px 4px; cursor: pointer; font-size: 13px; }
.ev:hover { background: #f5f5f5; }
.ev.past { opacity: 0.55; }
</style>
<video id="v" controls playsinline></video>
<div id="tl"></div>
<div id="info">Событий нет</div>
<div id="list"></div>
<script>
const events = __EVENTS__;
const colors = __COLORS__;
const video = document.getElementById("v");
const tl = document.getElementById("tl");
const info = document.getElementById("info");
const list = document.getElementById("list");
video.src = __SRC__;

function fmt(s) {
  const m = Math.floor(s / 60);
  const ss = Math.floor(s % 60);
  return String(m).padStart(2, "0") + ":" + String(ss).padStart(2, "0");
}

function seek(t) { video.currentTime = t; video.play(); }

video.addEventListener("loadedmetadata", () => {
  const dur = video.duration;
  if (!dur || !isFinite(dur)) return;
  events.forEach((e) => {
    const mark = document.createElement("div");
    mark.className = "mark";
    mark.style.left = (e.t / dur * 100) + "%";
    mark.style.background = colors[e.type] || "#888";
    mark.title = fmt(e.t) + "  " + e.message;
    mark.onclick = () => seek(e.t);
    tl.appendChild(mark);
    const row = document.createElement("div");
    row.className = "ev";
    row.innerHTML = "<b>" + fmt(e.t) + "</b>&nbsp; " + e.message;
    row.onclick = () => seek(e.t);
    list.appendChild(row);
  });
});

video.addEventListener("timeupdate", () => {
  let last = -1;
  events.forEach((e, i) => { if (e.t <= video.currentTime) last = i; });
  const rows = list.children;
  events.forEach((e, i) => rows[i].classList.toggle("past", i <= last));
  info.textContent = last >= 0
    ? fmt(events[last].t) + "  " + events[last].message
    : "Событий ещё не было";
});
</script>
"""


def html(video_url: str, events: list[dict], started_at: float) -> str:
    points = [
        {
            "t": max(0.0, event["timestamp"] - started_at),
            "type": event["type"],
            "message": event["message"],
        }
        for event in sorted(events, key=lambda e: e["timestamp"])
    ]
    return (
        _PAGE.replace("__EVENTS__", json.dumps(points, ensure_ascii=False).replace("</", "<\\/"))
        .replace("__COLORS__", json.dumps(_COLORS))
        .replace("__SRC__", json.dumps(video_url))
    )
