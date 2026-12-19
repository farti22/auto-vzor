# Чтение настроек анализатора из общей БД (только чтение).

import os

from contracts.settings import SettingsView

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://auto_vzor:auto_vzor@localhost:5432/auto_vzor",
)
cfg = SettingsView(DATABASE_URL)
