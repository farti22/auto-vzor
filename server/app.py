# Точка входа публичного API.

import logging

from fastapi import FastAPI

logging.basicConfig(level=logging.INFO)

from api.routes import router
from services.store import init
from services.streams import reconcile_sessions

init()
reconcile_sessions()

app = FastAPI(title="server")
app.include_router(router)
