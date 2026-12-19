# Точка входа анализатора.

from fastapi import FastAPI

from api.routes import router

app = FastAPI(title="analyzer")
app.include_router(router)
