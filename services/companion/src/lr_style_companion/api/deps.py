import secrets

from fastapi import Header, HTTPException, Request, status


def require_token(request: Request, authorization: str | None = Header(default=None)) -> None:
    settings = request.app.state.settings
    expected = f"Bearer {settings.token}"
    if authorization is None or not secrets.compare_digest(authorization, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unauthorized", "message": "missing or invalid bearer token"},
        )
