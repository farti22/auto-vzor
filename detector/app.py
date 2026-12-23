# Точка входа детектора.

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

logging.basicConfig(level=logging.INFO)

from api.routes import router
from contracts.load import start as start_load
from contracts.logfile import attach
from core.config import LOG_PATH
from services.server_client import export_metrics


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    attach(str(LOG_PATH))
    start_load("detector", export_metrics)
    yield


app = FastAPI(title="detector", lifespan=_lifespan)
app.include_router(router)
