# UI ходит только в server. Сессию берёт из URL.

import os

SERVER_URL = os.environ["SERVER_URL"]
SERVER_PUBLIC_URL = os.environ.get("SERVER_PUBLIC_URL", "http://localhost:8003")
ENV = os.environ.get("ENV", "dev").strip().lower()
DEV = ENV == "dev"
DEMO_API_KEY = os.environ["DEMO_API_KEY"] if DEV else os.environ.get("DEMO_API_KEY", "")
