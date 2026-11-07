# Чтение настроек детектора из общей БД server (только чтение).

from contracts.settings import SettingsView
from core.config import DB_PATH

cfg = SettingsView(DB_PATH)
