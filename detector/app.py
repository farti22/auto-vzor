# Точка входа детектора.

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

logging.basicConfig(level=logging.INFO)

from api.routes import router
from contracts.logfile import attach


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    attach("/data/logs/detector.log")
    yield


app = FastAPI(title="detector", lifespan=_lifespan)
app.include_router(router)
