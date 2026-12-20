# Прогон UI-страниц через AppTest против живого server.
# Запуск внутри контейнера ui (после `docker compose run -d --no-deps server`):
#   docker compose run --no-deps --rm -v $PWD:/repo -w /repo/ui \
#       -e SERVER_URL=http://server:8000 -e DEMO_API_KEY=key_demo ui python /repo/tests/ui_smoke.py

import os
from pathlib import Path

import requests
from streamlit.testing.v1 import AppTest

SERVER = os.environ["SERVER_URL"]
UI_DIR = Path(__file__).resolve().parent.parent / "ui"


def current_settings() -> dict:
    items = requests.get(f"{SERVER}/settings", timeout=5).json()
    return {item["key"]: item["current"] for item in items}


at = AppTest.from_file(str(UI_DIR / "app.py"))
at.run()
assert not at.exception, [str(e.value)[:200] for e in at.exception]
print("Демо: OK")

# Страница Настройки (рендер-функция та же, что вызывает st.Page)
open("/tmp/sett_smoke.py", "w").write(
    "import os\n"
    'os.environ.setdefault("SERVER_URL", "' + SERVER + '")\n'
    'os.environ.setdefault("DATA_DIR", "/tmp")\n'
    "import streamlit as st\n"
    "from services.backend import Backend\n"
    "from views import settings as settings_view\n"
    'st.set_page_config(page_title="t")\n'
    "settings_view.render(Backend())\n"
)
at = AppTest.from_file("/tmp/sett_smoke.py")
at.run()
assert not at.exception, [str(e.value)[:200] for e in at.exception]

# Сохранение: persist_k 6 -> 7
widget = [w for w in at.number_input if w.key == "sett_analyzer.persist_k"][0]
assert widget.value == 6, widget.value
widget.set_value(7)
at.run()
[b for b in at.button if b.label == "Сохранить"][0].click()
at.run()
assert not at.exception, [str(e.value)[:200] for e in at.exception]
assert current_settings()["analyzer.persist_k"] == 7
print("save: persist_k=7 на server")

# Откат одного поля кнопкой ↺ (виджет -> дефолт, server пока без изменений)
[b for b in at.button if b.key == "rollback_analyzer.persist_k"][0].click()
at.run()
widget = [w for w in at.number_input if w.key == "sett_analyzer.persist_k"][0]
assert widget.value == 6, widget.value
print("rollback: виджет вернулся к дефолту 6")

# Полный сброс
[b for b in at.button if b.label == "Сбросить всё к дефолту"][0].click()
at.run()
assert not at.exception, [str(e.value)[:200] for e in at.exception]
assert current_settings()["analyzer.persist_k"] == 6
print("reset all: server на дефолтах")

# Страница Наблюдаемость (рендер-функция та же, что вызывает st.Page)
open("/tmp/mon_smoke.py", "w").write(
    "import os\n"
    'os.environ.setdefault("SERVER_URL", "' + SERVER + '")\n'
    'os.environ.setdefault("DATA_DIR", "/tmp")\n'
    "import streamlit as st\n"
    "from services.backend import Backend\n"
    "from views import monitoring\n"
    'st.set_page_config(page_title="t")\n'
    "monitoring.render(Backend())\n"
)
at2 = AppTest.from_file("/tmp/mon_smoke.py")
at2.run()
assert not at2.exception, [str(e.value)[:200] for e in at2.exception]
print("Наблюдаемость: OK")

# Раздача видео для архива
response = requests.get(f"{SERVER}/videos/dtp_1.mp4", timeout=5, stream=True)
assert response.status_code == 200, response.status_code
print("GET /videos/dtp_1.mp4:", response.status_code)

# Страница Потоки
open("/tmp/arc_smoke.py", "w").write(
    "import os\n"
    'os.environ.setdefault("SERVER_URL", "' + SERVER + '")\n'
    'os.environ.setdefault("DATA_DIR", "/tmp")\n'
    "import streamlit as st\n"
    "from services.backend import Backend\n"
    "from views import archive\n"
    'st.set_page_config(page_title="t")\n'
    "archive.render(Backend())\n"
)
at3 = AppTest.from_file("/tmp/arc_smoke.py")
at3.run()
assert not at3.exception, [str(e.value)[:200] for e in at3.exception]
print("Потоки: OK, сессий в списке:", len(at3.selectbox) and len(at3.selectbox[0].options))

print("UI smoke OK")
