# Чтение настроек анализатора из общей БД server (только чтение).

import os
from pathlib import Path

from contracts.settings import SettingsView

DB_PATH = Path(os.environ.get("DB_PATH", "/data/server.db"))
cfg = SettingsView(DB_PATH)
