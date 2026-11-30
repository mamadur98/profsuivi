"""Création de l'application web."""

import shutil
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import NOM_APPLICATION, __version__, config
from .routes import pages, parametres, systeme
from .securite import ProtectionLocale
from .services.sauvegarde import ouvrir_base_avec_sauvegarde
from .web import page

DOSSIER_STATIQUE = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def _cycle_de_vie(app: FastAPI):
    yield
    app.state.moteur.dispose()


async def _erreur_http(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404:
        return page(
            request,
            "erreur.html",
            {"titre": "Page introuvable", "message": "Cette page n'existe pas."},
            status_code=404,
        )
    return await http_exception_handler(request, exc)


def creer_application(dossier_donnees: Path | None = None) -> FastAPI:
    """Prépare le dossier de données, ouvre la base (migrée si besoin) et monte les écrans."""
    emplacements = config.preparer(dossier_donnees)
    shutil.rmtree(emplacements.temporaire, ignore_errors=True)
    emplacements.temporaire.mkdir(parents=True, exist_ok=True)
    moteur = ouvrir_base_avec_sauvegarde(emplacements)

    app = FastAPI(
        title=NOM_APPLICATION,
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_cycle_de_vie,
    )
    app.state.emplacements = emplacements
    app.state.moteur = moteur
    app.add_middleware(ProtectionLocale)
    app.mount("/static", StaticFiles(directory=DOSSIER_STATIQUE), name="static")
    for module in (systeme, pages, parametres):
        app.include_router(module.router)
    app.add_exception_handler(StarletteHTTPException, _erreur_http)
    return app
