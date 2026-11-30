"""Écran Paramètres : sauvegarde, restauration, emplacement des données, version."""

import shutil
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from starlette.background import BackgroundTask

from ..navigation import PARAMETRES
from ..services.explorateur import ouvrir_dans_explorateur
from ..services.sauvegarde import (
    GARDER_AUTOMATIQUES,
    SauvegardeInvalide,
    creer_sauvegarde_export,
    lister_sauvegardes,
    restaurer,
)
from ..web import page

router = APIRouter(prefix="/parametres", include_in_schema=False)

MESSAGES = {
    "restauration_ok": (
        "Sauvegarde restaurée",
        "Tes données ont été remplacées par celles de la sauvegarde.",
    ),
}


def _afficher(request: Request, *, erreur: str | None = None, message=None, auto: str | None = None, status_code: int = 200):
    emplacements = request.app.state.emplacements
    return page(
        request,
        "parametres.html",
        {
            "ecran": PARAMETRES,
            "racine": emplacements.racine,
            "sauvegardes": lister_sauvegardes(emplacements),
            "garder": GARDER_AUTOMATIQUES,
            "erreur": erreur,
            "message": message,
            "auto": auto,
        },
        status_code=status_code,
    )


@router.get("", response_class=HTMLResponse)
def parametres(request: Request, message: str | None = None, auto: str | None = None) -> HTMLResponse:
    return _afficher(request, message=MESSAGES.get(message or ""), auto=auto)


@router.post("/sauvegarde")
def exporter(request: Request) -> FileResponse:
    chemin = creer_sauvegarde_export(request.app.state.emplacements)
    return FileResponse(
        chemin,
        media_type="application/zip",
        filename=chemin.name,
        background=BackgroundTask(shutil.rmtree, chemin.parent, ignore_errors=True),
    )


@router.post("/restaurer", response_class=HTMLResponse)
def restaurer_sauvegarde(
    request: Request,
    fichier: UploadFile | None = File(None),
    confirmation: str | None = Form(None),
):
    if not confirmation:
        return _afficher(
            request,
            erreur="Coche la case de confirmation : la restauration remplace tes données actuelles.",
            status_code=400,
        )
    if fichier is None or not fichier.filename:
        return _afficher(request, erreur="Choisis un fichier de sauvegarde (.zip).", status_code=400)

    emplacements = request.app.state.emplacements
    recu = emplacements.temporaire / f"import-{uuid4().hex}.zip"
    try:
        with recu.open("wb") as sortie:
            shutil.copyfileobj(fichier.file, sortie)
        resultat = restaurer(emplacements, recu, request.app.state.moteur)
    except SauvegardeInvalide as erreur:
        return _afficher(request, erreur=str(erreur), status_code=400)
    finally:
        recu.unlink(missing_ok=True)
    request.app.state.moteur = resultat.moteur
    return RedirectResponse(
        f"/parametres?message=restauration_ok&auto={quote(resultat.sauvegarde_auto.name)}",
        status_code=303,
    )


@router.get("/sauvegardes/{nom}")
def telecharger_sauvegarde(request: Request, nom: str) -> FileResponse:
    for info in lister_sauvegardes(request.app.state.emplacements):
        if info.nom == nom:
            return FileResponse(info.chemin, media_type="application/zip", filename=info.nom)
    raise HTTPException(status_code=404)


@router.post("/ouvrir-dossier")
def ouvrir_dossier(request: Request) -> RedirectResponse:
    racine: Path = request.app.state.emplacements.racine
    ouvrir_dans_explorateur(racine)
    return RedirectResponse("/parametres", status_code=303)
