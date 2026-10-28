# Точка входа детектора.

import logging

from fastapi import FastAPI

logging.basicConfig(level=logging.INFO)

from api.routes import router

app = FastAPI(title="detector")
app.include_router(router)
