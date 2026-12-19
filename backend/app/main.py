"""Application FastAPI de NEORYS."""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import (
    admin,
    administration,
    analysis,
    attendance,
    auth,
    capsules,
    class_tests,
    country_packs,
    courses,
    exams,
    family,
    home,
    library,
    lti,
    notifications,
    offline,
    referential,
    resources,
    review,
    students,
    tutor,
)
from app.config import get_settings
from app.db import get_engine
from app.i18n.messages import parse_accept_language, ui_language


class UiLocaleMiddleware:
    """Langue des textes produits par le serveur : en-tête Accept-Language (posé par l'interface)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        header = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"accept-language"), None)
        with ui_language(parse_accept_language(header)):
            await self.app(scope, receive, send)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # E-mails des notifications (espace Vie de classe) : envoyés par le serveur lui-même si un SMTP est configuré.
    from app.services.notifications import start_sender_loop

    start_sender_loop()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        lifespan=lifespan,
        title="NEORYS API",
        version="0.1.0",
        description="Noyau de la plateforme NEORYS : référentiel, traces, preuves, diagnostics, tuteur.",
    )
    app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins, allow_credentials=True,
                       allow_methods=["*"], allow_headers=["*"])
    app.add_middleware(UiLocaleMiddleware)
    for r in (auth.router, courses.router, students.router, referential.router, analysis.router, admin.router,
              resources.router, tutor.router, review.router, capsules.router, administration.router, home.router,
              country_packs.router, offline.router, exams.router, lti.router, lti.grades, family.router,
              notifications.router, library.router, attendance.router, class_tests.router):
        app.include_router(r)

    @app.get("/api/health", tags=["santé"])
    def health():
        with get_engine().connect() as c:
            c.execute(text("SELECT 1"))
        return {"status": "ok"}

    return app


app = create_app()
