"""Écran Paramètres : profil, sauvegarde, restauration, emplacement des données, version.

Accessible même avant la fin de l'assistant de démarrage (pour restaurer une sauvegarde).
"""

import shutil
from pathlib import Path
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlmodel import Session
from starlette.background import BackgroundTask

from ..db import obtenir_session
from ..navigation import PARAMETRES
from ..services import ia
from ..services.annee import enregistrer_profil, lire_profil
from ..services.erreurs import ErreursSaisie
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


def _afficher(
    request: Request,
    *,
    erreur: str | None = None,
    auto: str | None = None,
    profil: dict | None = None,
    erreurs: dict | None = None,
    erreur_cle: str | None = None,
    test_cle: tuple[bool, str] | None = None,
    mise_a_jour_etat: tuple[bool, str, str | None] | None = None,
    status_code: int = 200,
):
    emplacements = request.app.state.emplacements
    if profil is None:
        with Session(request.app.state.moteur) as session:
            profil = lire_profil(session)
    return page(
        request,
        "parametres.html",
        {
            "ecran": PARAMETRES,
            "racine": emplacements.racine,
            "sauvegardes": lister_sauvegardes(emplacements),
            "garder": GARDER_AUTOMATIQUES,
            "erreur": erreur,
            "auto": auto,
            "profil": profil,
            "erreurs": erreurs or {},
            "erreur_cle": erreur_cle,
            "test_cle": test_cle,
            "reglages_ia": (reglages_ia := ia.lire_reglages(emplacements)),
            "cle_enregistree": ia.cle_masquee(reglages_ia.cle),
            "services_ia": ia.SERVICES,
            "annees": _annees(request),
            "mise_a_jour_etat": mise_a_jour_etat,
            "reglages_annee": _reglages(request),
        },
        status_code=status_code,
    )


def _reglages(request: Request) -> dict:
    from ..services import mise_a_jour, vocabulaire
    from ..services.annee import annee_active
    from ..services.calendrier import ZONES

    with Session(request.app.state.moteur) as session:
        annee = annee_active(session)
        return {"zone": annee.zone_vacances if annee else "", "zones": ZONES, "vocabulaire": vocabulaire.lire(session),
                "depot": mise_a_jour.depot(), "installation": mise_a_jour.dossier_installation() is not None}  # fmt: skip


def _annees(request: Request) -> list:
    from ..services import nouvelle_annee

    with Session(request.app.state.moteur) as session:
        return nouvelle_annee.lister(session)


@router.get("", response_class=HTMLResponse)
def parametres(request: Request, auto: str | None = None) -> HTMLResponse:
    return _afficher(request, auto=auto)


@router.post("/profil", response_class=HTMLResponse)
def enregistrer_le_profil(
    request: Request,
    nom: str = Form(""),
    matiere: str = Form(""),
    session: Session = Depends(obtenir_session),
):
    try:
        enregistrer_profil(session, nom, matiere)
    except ErreursSaisie as erreur:
        profil = {"nom": nom, "matiere": matiere}
        return _afficher(request, profil=profil, erreurs=erreur.erreurs, status_code=400)
    return RedirectResponse("/parametres?ok=profil_enregistre", status_code=303)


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
        f"/parametres?ok=restauration_ok&auto={quote(resultat.sauvegarde_auto.name)}",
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


# --- Clé API Claude -----------------------------------------------------------------


@router.post("/cle", response_class=HTMLResponse)
def enregistrer_la_cle(request: Request, cle: str = Form("")):
    try:
        ia.enregistrer_cle(request.app.state.emplacements, cle)
    except ia.ErreurIA as erreur:
        return _afficher(request, erreur_cle=str(erreur), status_code=400)
    return RedirectResponse("/parametres?ok=cle_enregistree#cle-api", status_code=303)


@router.post("/ia", response_class=HTMLResponse)
def enregistrer_service_ia(request: Request, url: str = Form(""), modele: str = Form(""), cle: str = Form("")):
    try:
        ia.enregistrer_compatible(request.app.state.emplacements, url, modele, cle)
    except ia.ErreurIA as erreur:
        return _afficher(request, erreur_cle=str(erreur), status_code=400)
    return RedirectResponse("/parametres?ok=ia_enregistree#cle-api", status_code=303)


@router.post("/cle/tester", response_class=HTMLResponse)
def tester_la_cle(request: Request):
    try:
        message = ia.tester(request.app.state.emplacements)
    except ia.ErreurIA as erreur:
        return _afficher(request, test_cle=(False, str(erreur)))
    return _afficher(request, test_cle=(True, message))


@router.post("/cle/supprimer")
def supprimer_la_cle(request: Request):
    ia.supprimer_cle(request.app.state.emplacements)
    return RedirectResponse("/parametres?ok=cle_supprimee#cle-api", status_code=303)


# --- Zone de vacances, vocabulaire, mises à jour ------------------------------------


@router.post("/zone")
def enregistrer_zone(zone: str = Form(""), session: Session = Depends(obtenir_session)):
    from ..services.annee import annee_active
    from ..services.calendrier import ZONES

    annee = annee_active(session)
    if annee is not None and zone in ZONES:
        annee.zone_vacances = zone
        session.add(annee)
        session.commit()
    return RedirectResponse("/parametres?ok=enregistre#reglages", status_code=303)


@router.post("/vocabulaire")
def enregistrer_vocabulaire(bloc: str = Form(""), activite: str = Form(""), dossier: str = Form(""), session: Session = Depends(obtenir_session)):
    from ..services import vocabulaire

    vocabulaire.enregistrer(session, {"bloc": bloc, "activite": activite, "dossier": dossier})
    return RedirectResponse("/parametres?ok=enregistre#reglages", status_code=303)


@router.post("/mise-a-jour/verifier", response_class=HTMLResponse)
def verifier_mise_a_jour(request: Request):
    from ..services import mise_a_jour

    try:
        version = mise_a_jour.derniere_version()
    except mise_a_jour.ErreurMiseAJour as erreur:
        return _afficher(request, mise_a_jour_etat=(False, str(erreur), None))
    if mise_a_jour.plus_recente(version.numero):
        return _afficher(request, mise_a_jour_etat=(True, f"La version {version.numero} est disponible.", version.numero))
    return _afficher(request, mise_a_jour_etat=(True, "Tu as déjà la dernière version.", None))


@router.post("/mise-a-jour/installer", response_class=HTMLResponse)
def installer_mise_a_jour(request: Request):
    from ..services import mise_a_jour

    try:
        numero = mise_a_jour.installer(request.app.state.emplacements)
    except mise_a_jour.ErreurMiseAJour as erreur:
        return _afficher(request, mise_a_jour_etat=(False, str(erreur), None), status_code=400)
    message = f"La version {numero} est installée. Ferme ProfSuivi (la fenêtre du terminal) et relance-le pour l'utiliser."
    return _afficher(request, mise_a_jour_etat=(True, message, None))
