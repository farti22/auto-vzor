# Точка входа публичного API.

from fastapi import FastAPI

from api.routes import router
from services.store import init
from services.streams import reconcile_sessions

init()
reconcile_sessions()

app = FastAPI(title="server")
app.include_router(router)
