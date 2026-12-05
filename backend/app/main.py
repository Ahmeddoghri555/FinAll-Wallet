import logging
import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.core.config import settings

logger = logging.getLogger("finall_wallet.api")
if not logger.handlers:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

app = FastAPI(
    title="FinAll-Wallet API",
    version="0.1.0",
    docs_url=f"{settings.API_PREFIX}/docs",
    openapi_url=f"{settings.API_PREFIX}/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)

_request_timestamps: dict[str, deque[float]] = defaultdict(deque)
_RATE_LIMIT_WINDOW_SECONDS = 60.0


def _get_client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


@app.middleware("http")
async def rate_limit_and_security_headers(request: Request, call_next):
    client_ip = _get_client_ip(request)
    now = time.monotonic()
    window = _request_timestamps[client_ip]

    while window and (now - window[0]) >= _RATE_LIMIT_WINDOW_SECONDS:
        window.popleft()

    if len(window) >= settings.RATE_LIMIT_PER_MINUTE:
        return JSONResponse(
            status_code=429,
            content={"detail": "Trop de requêtes, veuillez réessayer plus tard"},
        )

    window.append(now)

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Erreur non gérée sur %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Erreur interne du serveur"},
    )


@app.get(f"{settings.API_PREFIX}/health", tags=["System"])
def health_check() -> dict[str, str]:
    return {"status": "ok", "env": settings.APP_ENV}

# Points de branchement pour les modules de l'équipe :
# from backend.app.modules.identity.router import router as identity_router
# from backend.app.modules.wallet.router import router as wallet_router
# from backend.app.modules.behavior.router import router as behavior_router
# app.include_router(identity_router, prefix=f"{settings.API_PREFIX}/auth", tags=["Identity"])
# app.include_router(wallet_router, prefix=f"{settings.API_PREFIX}/wallet", tags=["Wallet"])
# app.include_router(behavior_router, prefix=f"{settings.API_PREFIX}/behavior", tags=["Behavior"])
