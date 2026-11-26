# Чтение настроек server из своей же БД (только чтение).

from contracts.settings import SettingsView
from core.config import DATABASE_URL

cfg = SettingsView(DATABASE_URL)
