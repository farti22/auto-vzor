# Точка входа публичного API.

from fastapi import FastAPI

from api.routes import router
from services.store import init

init()

app = FastAPI(title="server")
app.include_router(router)
