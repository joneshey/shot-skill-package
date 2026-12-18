from fastapi import FastAPI

from .api import health
from .config import Settings


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="LR Style Companion", version=settings.service_version)
    app.state.settings = settings
    app.include_router(health.router)
    return app
