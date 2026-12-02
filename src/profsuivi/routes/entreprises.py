"""Écran Entreprises : banque d'entreprises réelles ou fictives (contexte des documents générés)."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session

from ..db import obtenir_session
from ..dependances import exiger_demarrage
from ..modeles import Entreprise
from ..navigation import ECRANS
from ..services import entreprises as banque
from ..services import generateur as gen
from ..services import ia
from ..services.erreurs import ErreurSaisie
from ..web import page

router = APIRouter(prefix="/entreprises", include_in_schema=False, dependencies=[Depends(exiger_demarrage)])

ECRAN = next(e for e in ECRANS if e.chemin == "/entreprises")


def _afficher(request: Request, session: Session, filtre: str = "toutes", choisie: Entreprise | None = None,
              erreur: str | None = None, valeurs: dict | None = None, status_code: int = 200):  # fmt: skip
    filtre = filtre if filtre in banque.FILTRES else "toutes"
    liste = banque.lister(session, filtre)
    if choisie is None and liste:
        choisie = liste[0]
    return page(
        request,
        "entreprises/page.html",
        {
            "ecran": ECRAN, "filtre": filtre, "filtres": banque.FILTRES, "liste": liste, "choisie": choisie,
            "usages": banque.nombre_documents(session), "documents": banque.documents(session, choisie) if choisie else [],
            "erreur": erreur, "valeurs": valeurs or {}, "resume": gen.resume, "date_courte": gen.date_courte,
        },  # fmt: skip
        status_code=status_code,
    )


def _entreprise(session: Session, identifiant: int) -> Entreprise:
    entreprise = session.get(Entreprise, identifiant)
    if entreprise is None:
        raise HTTPException(status_code=404)
    return entreprise


@router.get("", response_class=HTMLResponse)
def entreprises(request: Request, filtre: str = "toutes", id: int | None = None, session: Session = Depends(obtenir_session)):
    return _afficher(request, session, filtre, session.get(Entreprise, id) if id else None)


@router.post("", response_class=HTMLResponse)
def ajouter(request: Request, action: str = Form("manuelle"), nom: str = Form(""), reelle: str = Form("1"), session: Session = Depends(obtenir_session)):
    emplacements = request.app.state.emplacements
    try:
        if action == "reelle":
            entreprise = banque.ajouter_reelle(session, emplacements, nom)
        elif action == "fictive":
            entreprise = banque.inventer(session, emplacements, nom)
        else:
            entreprise = banque.creer(session, nom, reelle == "1")
    except (ErreurSaisie, ia.ErreurIA) as probleme:
        session.rollback()
        return _afficher(request, session, erreur=str(probleme), valeurs={"nom": nom}, status_code=400)
    return RedirectResponse(f"/entreprises?id={entreprise.id}&ok=entreprise_ajoutee", status_code=303)


@router.post("/{identifiant}", response_class=HTMLResponse)
def modifier(
    request: Request,
    identifiant: int,
    nom: str = Form(""),
    secteur: str = Form(""),
    activite: str = Form(""),
    themes: str = Form(""),
    regles_chiffres: str = Form(""),
    donnees_fictives: str = Form(""),
    fil_rouge: str = Form(""),
    session: Session = Depends(obtenir_session),
):
    entreprise = _entreprise(session, identifiant)
    try:
        banque.modifier(session, entreprise, nom=nom, secteur=secteur, activite=activite, themes=themes,
                        regles_chiffres=regles_chiffres, donnees_fictives=donnees_fictives, fil_rouge=bool(fil_rouge))  # fmt: skip
    except ErreurSaisie as probleme:
        session.rollback()
        return _afficher(request, session, choisie=_entreprise(session, identifiant), erreur=str(probleme), status_code=400)
    return RedirectResponse(f"/entreprises?id={identifiant}&ok=enregistre", status_code=303)


@router.post("/{identifiant}/supprimer")
def supprimer(identifiant: int, session: Session = Depends(obtenir_session)):
    banque.supprimer(session, _entreprise(session, identifiant))
    return RedirectResponse("/entreprises?ok=entreprise_supprimee", status_code=303)
