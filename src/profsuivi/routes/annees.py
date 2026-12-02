"""Nouvelle année (archivage et remise à zéro) et consultation des années archivées."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session

from ..db import obtenir_session
from ..dependances import exiger_demarrage
from ..services import nouvelle_annee as na
from ..services.annee import annee_active
from ..services.erreurs import ErreurSaisie
from ..services.sauvegarde import MOTIF_NOUVELLE_ANNEE, creer_sauvegarde_auto
from ..web import page

router = APIRouter(include_in_schema=False, dependencies=[Depends(exiger_demarrage)])


def _formulaire(request: Request, session: Session, valeurs: dict | None = None, erreur: str | None = None, status_code: int = 200):
    annee = annee_active(session)
    valeurs = valeurs or {"libelle": na.annee_suivante(annee.libelle), "garder": set(na.A_GARDER), "reprendre": False}
    return page(
        request,
        "nouvelle_annee.html",
        {"annee": annee, "valeurs": valeurs, "erreur": erreur, "a_garder": na.A_GARDER},
        status_code=status_code,
    )


@router.get("/nouvelle-annee", response_class=HTMLResponse)
def formulaire(request: Request, session: Session = Depends(obtenir_session)):
    return _formulaire(request, session)


@router.post("/nouvelle-annee", response_class=HTMLResponse)
def demarrer(
    request: Request,
    libelle: str = Form(""),
    garder: list[str] = Form(default_factory=list),
    reprendre: str = Form(""),
    confirmation: str = Form(""),
    session: Session = Depends(obtenir_session),
):
    valeurs = {"libelle": libelle, "garder": set(garder), "reprendre": bool(reprendre)}
    if not confirmation:
        return _formulaire(request, session, valeurs, "Coche la case de confirmation : l'année en cours va être archivée.", 400)
    emplacements = request.app.state.emplacements
    try:
        creer_sauvegarde_auto(emplacements, MOTIF_NOUVELLE_ANNEE)
        na.demarrer(session, emplacements, libelle, set(garder) & set(na.A_GARDER), bool(reprendre))
    except ErreurSaisie as probleme:
        session.rollback()
        return _formulaire(request, session, valeurs, str(probleme), 400)
    reponse = RedirectResponse("/demarrage", status_code=303)
    reponse.delete_cookie(na.COOKIE)
    return reponse


@router.post("/annees/consulter")
def consulter(annee: int = Form(...), session: Session = Depends(obtenir_session)):
    if na.archivee(session, annee) is None:
        raise HTTPException(status_code=404)
    reponse = RedirectResponse("/", status_code=303)
    reponse.set_cookie(na.COOKIE, str(annee), httponly=True, samesite="strict")
    return reponse


@router.post("/annees/revenir")
def revenir():
    reponse = RedirectResponse("/", status_code=303)
    reponse.delete_cookie(na.COOKIE)
    return reponse
