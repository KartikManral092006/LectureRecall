import hmac
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ai_service.settings import ApiSettings, load_api_settings

bearer_scheme = HTTPBearer(auto_error=False)


def tokens_match(given_token: str, expected_token: str) -> bool:
    return hmac.compare_digest(given_token.encode(), expected_token.encode())


def require_internal_token(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> None:
    expected_token = request.app.state.settings.internal_api_token
    if credentials is None or not tokens_match(credentials.credentials, expected_token):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid internal API token.",
            headers={"WWW-Authenticate": "Bearer"},
        )


def create_app(settings: ApiSettings) -> FastAPI:
    app = FastAPI(
        title="LectureRecall internal AI API",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(require_internal_token)],
    )
    app.state.settings = settings

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


def create_app_from_environment() -> FastAPI:
    return create_app(load_api_settings())
