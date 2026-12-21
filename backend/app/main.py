from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.documents import router as documents_router
from app.api.routes.health import router as health_router
from app.api.routes.poems import router as poems_router
from app.core.config import Settings, get_settings


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        debug=resolved_settings.debug,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_credentials=resolved_settings.cors_allow_credentials,
        allow_methods=resolved_settings.cors_allow_methods,
        allow_headers=resolved_settings.cors_allow_headers,
    )

    application.include_router(health_router, prefix=resolved_settings.api_v1_prefix)
    application.include_router(documents_router, prefix=resolved_settings.api_v1_prefix)
    application.include_router(poems_router, prefix=resolved_settings.api_v1_prefix)

    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    startup_settings = get_settings()
    uvicorn.run(
        "app.main:app",
        host=startup_settings.api_host,
        port=startup_settings.api_port,
        reload=startup_settings.app_env == "development",
    )

