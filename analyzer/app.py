# Точка входа анализатора.

import logging
import os
from contextlib import asynccontextmanager

import requests
from fastapi import FastAPI

from api.routes import router
from contracts.load import start as start_load

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("analyzer")
_SERVER = os.environ.get("SERVER_URL", "http://server:8000")


def _export(service: str, points: list[dict]) -> None:
    try:
        requests.post(
            f"{_SERVER}/metrics",
            json={"service": service, "points": points},
            timeout=3,
        )
    except requests.RequestException:
        log.warning("server не принял нагрузку")


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    start_load("analyzer", _export)
    yield


app = FastAPI(title="analyzer", lifespan=_lifespan)
app.include_router(router)
