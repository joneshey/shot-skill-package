from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .adapters.storage.filesystem import FilesystemSessionStore
from .api import health, sessions
from .application.sessions import SessionService
from .config import Settings
from .domain.enums import ErrorCode
from .domain.errors import ServiceError

_ERROR_STATUS: dict[ErrorCode, int] = {
    ErrorCode.VALIDATION_FAILED: 422,
    ErrorCode.NOT_FOUND: 404,
    ErrorCode.INVALID_STATE: 409,
    ErrorCode.PREVIEW_STALE: 409,
    ErrorCode.PHOTO_UNRESOLVED: 404,
    ErrorCode.PHOTO_OFFLINE: 409,
}


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="LR Style Companion", version=settings.service_version)
    app.state.settings = settings
    store = FilesystemSessionStore(settings.workspace_dir)
    app.state.store = store
    app.state.session_service = SessionService(store)

    @app.exception_handler(ServiceError)
    async def handle_service_error(request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=_ERROR_STATUS.get(exc.code, 400), content=exc.to_dict())

    app.include_router(health.router)
    app.include_router(sessions.router)
    return app
