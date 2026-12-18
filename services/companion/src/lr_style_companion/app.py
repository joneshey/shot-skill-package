from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from .adapters.agent.rules import RuleBasedAgentProvider
from .adapters.imaging.histogram import PillowHistogramAnalyzer
from .adapters.imaging.reference import PillowReferenceImageProcessor
from .adapters.storage.filesystem import FilesystemSessionStore
from .api import analysis, handoffs, health, plans, proofing, reviews, sessions
from .application.analysis import PreviewService
from .application.handoff import HandoffService
from .application.master import MasterService
from .application.planning import PlanService
from .application.proofing import ProofingService
from .application.review import ReceiptService, ReviewService
from .application.sessions import SessionService
from .application.targets import TargetService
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
    ErrorCode.AGENT_UNAVAILABLE: 503,
    ErrorCode.AGENT_INVALID_OUTPUT: 422,
}


def create_app(settings: Settings) -> FastAPI:
    app = FastAPI(title="LR Style Companion", version=settings.service_version)
    app.state.settings = settings
    store = FilesystemSessionStore(settings.workspace_dir)
    app.state.store = store
    app.state.session_service = SessionService(store)
    app.state.target_service = TargetService(store, PillowReferenceImageProcessor())
    app.state.master_service = MasterService(store)
    app.state.proofing_service = ProofingService(
        store,
        RuleBasedAgentProvider(),
        app.state.master_service,
    )
    app.state.preview_service = PreviewService(store, PillowHistogramAnalyzer())
    app.state.plan_service = PlanService(store)
    app.state.receipt_service = ReceiptService(store)
    app.state.review_service = ReviewService(store)
    app.state.handoff_service = HandoffService(store, settings)

    @app.exception_handler(ServiceError)
    async def handle_service_error(request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(status_code=_ERROR_STATUS.get(exc.code, 400), content=exc.to_dict())

    app.include_router(health.router)
    app.include_router(sessions.router)
    app.include_router(proofing.router)
    app.include_router(analysis.router)
    app.include_router(plans.router)
    app.include_router(reviews.router)
    app.include_router(handoffs.router)
    return app
