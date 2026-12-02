"""Création de l'application web."""

import shutil
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import NOM_APPLICATION, __version__, config
from .dependances import DemarrageRequis, LectureSeule
from .routes import annees, bibliotheque, exports, cahier, demarrage, entreprises, generateur, emploi_du_temps, etablissements, pages, parametres, referentiel, systeme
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


async def _lecture_seule(request: Request, exc: LectureSeule):
    return page(
        request,
        "erreur.html",
        {"titre": "Année archivée : lecture seule",
         "message": f"Tu consultes l'année {exc.annee.libelle}, archivée : elle ne peut plus être modifiée. Reviens à l'année en cours pour travailler."},  # fmt: skip
        status_code=403,
    )


async def _vers_demarrage(request: Request, exc: DemarrageRequis):
    return RedirectResponse("/demarrage", status_code=303)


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
    for routeur in (
        systeme.router,
        pages.router,
        pages.libre,
        demarrage.router,
        etablissements.router,
        referentiel.router,
        bibliotheque.router,
        emploi_du_temps.router,
        cahier.router,
        generateur.router,
        entreprises.router,
        parametres.router,
        annees.router,
        exports.router,
    ):
        app.include_router(routeur)
    app.add_exception_handler(StarletteHTTPException, _erreur_http)
    app.add_exception_handler(DemarrageRequis, _vers_demarrage)
    app.add_exception_handler(LectureSeule, _lecture_seule)
    return app
