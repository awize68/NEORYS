"""Application FastAPI de NEORYS."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import (
    admin,
    administration,
    analysis,
    auth,
    capsules,
    courses,
    home,
    referential,
    resources,
    review,
    students,
    tutor,
)
from app.config import get_settings
from app.db import get_engine


def create_app() -> FastAPI:
    app = FastAPI(
        title="NEORYS API",
        version="0.1.0",
        description="Noyau de la plateforme NEORYS : référentiel, traces, preuves, diagnostics, tuteur.",
    )
    app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])
    for r in (auth.router, courses.router, students.router, referential.router, analysis.router, admin.router,
              resources.router, tutor.router, review.router, capsules.router, administration.router, home.router):
        app.include_router(r)

    @app.get("/api/health", tags=["santé"])
    def health():
        with get_engine().connect() as c:
            c.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


app = create_app()
