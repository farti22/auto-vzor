# Плеер архива: видео, полоска меток и список событий.
# Клик по метке или строке перематывает ролик.
# Шаблон обычная строка (не f-string): подстановки через .replace, в JS/CSS
# фигурные скобки одинарные.

import json

_COLORS = {
    "attention": "#f9a825",
    "approaching": "#ef6c00",
    "collision_risk": "#c62828",
    "encroaching": "#6a1b9a",
    "sudden_appearance": "#6a1b9a",
    "hard_brake": "#ad1457",
    "drift": "#1565c0",
}
_LABELS = {
    "attention": "Внимание",
    "approaching": "Приближение",
    "collision_risk": "Риск столкновения",
    "encroaching": "Въезд в полосу",
    "sudden_appearance": "Появление",
    "hard_brake": "Резкое торможение",
    "drift": "Съезд",
}

_PAGE = """<!doctype html><meta charset="utf-8">
<style>
body { font-family: sans-serif; margin: 0; color: #263238; }
#v { width: 100%; max-height: 420px; background: #111; border-radius: 8px; }
#tl { position: relative; height: 14px; background: #eceff1; border-radius: 7px; margin: 12px 0 8px; }
.mark { position: absolute; top: -3px; height: 20px; width: 6px; cursor: pointer; border-radius: 2px; }
.mark:hover { outline: 2px solid #263238; }
#legend { display: flex; flex-wrap: wrap; gap: 10px 16px; font-size: 13px; margin: 4px 0 8px; }
.lg { display: inline-flex; align-items: center; gap: 6px; }
.lg i { width: 10px; height: 10px; border-radius: 2px; display: inline-block; }
#info { font-size: 15px; min-height: 22px; margin: 4px 0 8px; }
#list { max-height: 220px; overflow-y: auto; }
.ev { padding: 8px 10px; cursor: pointer; font-size: 14px; border-left: 4px solid #b0bec5; margin-bottom: 4px; background: #fafafa; border-radius: 4px; }
.ev:hover { background: #f0f4f8; }
.ev.past { opacity: 0.55; }
.ev b { margin-right: 8px; }
</style>
<video id="v" controls playsinline></video>
<div id="tl"></div>
<div id="legend"></div>
<div id="info">Нажмите на метку или строку, чтобы перейти к моменту</div>
<div id="list"></div>
<script>
const events = __EVENTS__;
const colors = __COLORS__;
const labels = __LABELS__;
const video = document.getElementById("v");
const tl = document.getElementById("tl");
const info = document.getElementById("info");
const list = document.getElementById("list");
const legend = document.getElementById("legend");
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
  const seen = {};
  events.forEach((e) => {
    if (!seen[e.type]) {
      seen[e.type] = true;
      const item = document.createElement("span");
      item.className = "lg";
      const swatch = document.createElement("i");
      swatch.style.background = colors[e.type] || "#888";
      item.appendChild(swatch);
      item.appendChild(document.createTextNode(labels[e.type] || e.type));
      legend.appendChild(item);
    }
    const mark = document.createElement("div");
    mark.className = "mark";
    mark.style.left = (e.t / dur * 100) + "%";
    mark.style.background = colors[e.type] || "#888";
    mark.title = fmt(e.t) + "  " + e.message;
    mark.onclick = () => seek(e.t);
    tl.appendChild(mark);
    const row = document.createElement("div");
    row.className = "ev";
    row.style.borderLeftColor = colors[e.type] || "#888";
    const time = document.createElement("b");
    time.textContent = fmt(e.t);
    row.appendChild(time);
    row.appendChild(document.createTextNode(e.message));
    row.onclick = () => seek(e.t);
    list.appendChild(row);
  });
  info.textContent = events.length
    ? "Нажмите на метку или строку, чтобы перейти к моменту"
    : "Событий в этой записи нет";
});

video.addEventListener("timeupdate", () => {
  if (!events.length) return;
  let last = -1;
  events.forEach((e, i) => { if (e.t <= video.currentTime) last = i; });
  const rows = list.children;
  events.forEach((e, i) => { if (rows[i]) rows[i].classList.toggle("past", i <= last); });
  info.textContent = last >= 0
    ? fmt(events[last].t) + "  " + events[last].message
    : "Событие появится здесь, когда ролик до него дойдёт";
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
        .replace("__LABELS__", json.dumps(_LABELS, ensure_ascii=False))
        .replace("__SRC__", json.dumps(video_url))
    )
