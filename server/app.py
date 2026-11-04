# Точка входа публичного API.

from fastapi import FastAPI

from api.routes import router
from services.store import init
from services.streams import revive_sessions

init()
revive_sessions()

app = FastAPI(title="server")
app.include_router(router)
