"""Unified FastAPI + SQLite application hosting /ledger, /merkle, and /codebreaker.

Designed for clean mounting of additional services (e.g. Q9 skill-quest) later.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

try:
    from .codebreaker import router as codebreaker_router
    from .config import Settings, get_settings
    from .db import init_db
    from .ledger import router as ledger_router
    from .merkle import router as merkle_router
except ImportError:
    from codebreaker import router as codebreaker_router
    from config import Settings, get_settings
    from db import init_db
    from ledger import router as ledger_router
    from merkle import router as merkle_router


def create_app(
    settings: Settings | None = None,
    sqlite_path: str | None = None,
) -> FastAPI:
    resolved_settings = settings or get_settings()
    resolved_db_path = sqlite_path or resolved_settings.sqlite_path

    # Ensure schema exists immediately even if caller skips lifespan hooks.
    init_db(resolved_db_path)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        init_db(resolved_db_path)
        yield

    application = FastAPI(
        title="TDS GA8 Unified Services (Q6–Q8)",
        version="1.0.0",
        lifespan=lifespan,
    )
    application.state.settings = resolved_settings
    application.state.sqlite_path = resolved_db_path

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/")
    def root() -> dict[str, object]:
        return {
            "service": "tds-ga8-services",
            "status": "ok",
            "routes": {
                "health": "/health",
                "ledger": "/ledger",
                "merkle": "/merkle",
                "codebreaker": "/codebreaker",
            },
        }

    @application.get("/health")
    def health() -> dict[str, object]:
        return {
            "status": "ok",
            "services": ["ledger", "merkle", "codebreaker"],
        }

    application.include_router(ledger_router)
    application.include_router(merkle_router)
    application.include_router(codebreaker_router)
    return application


app = create_app()
