# Чтение настроек детектора из общей БД server (только чтение).

from contracts.settings import SettingsView
from core.config import DATABASE_URL

cfg = SettingsView(DATABASE_URL)
