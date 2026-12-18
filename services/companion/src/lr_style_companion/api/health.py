from fastapi import APIRouter, Request

router = APIRouter(tags=["health"])


@router.get("/v1/health")
def health(request: Request) -> dict[str, str]:
    settings = request.app.state.settings
    return {
        "status": "ok",
        "service_version": settings.service_version,
        "api_version": settings.api_version,
        "schema_version": settings.schema_version,
    }
