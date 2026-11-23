from fastapi import FastAPI

from . import runtime
from .config import get_settings, settings
from .hidden import router as hidden_router
from .items import router as items_router
from .register import register_routes


def create_app() -> FastAPI:
    current = get_settings()
    app = FastAPI()
    app.include_router(items_router, prefix=f"{current.api_prefix}{settings.API_V1_STR}")
    app.include_router(hidden_router, prefix=runtime.prefix())
    register_routes(app)
    return app
