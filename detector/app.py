# Точка входа детектора.

from fastapi import FastAPI

from api.routes import router

app = FastAPI(title="detector")
app.include_router(router)
