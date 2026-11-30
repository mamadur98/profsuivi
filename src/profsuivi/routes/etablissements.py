"""Écran Établissements : liste à gauche, fiche de l'établissement choisi à droite.

Les champs simples de la fiche (nom, ville, période, contacts, infos pratiques)
s'enregistrent automatiquement (HTMX). Les classes s'ajoutent et se modifient
avec des formulaires classiques.
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel
from sqlmodel import Session

from ..db import obtenir_session
from ..dependances import annee_courante, exiger_demarrage
from ..modeles import AnneeScolaire, Etablissement
from ..navigation import ECRANS
from ..services import etablissements as etabs
from ..services.erreurs import ErreurSaisie
from ..web import page

router = APIRouter(prefix="/etablissements", include_in_schema=False, dependencies=[Depends(exiger_demarrage)])

ECRAN = next(e for e in ECRANS if e.chemin == "/etablissements")


class FormulaireFiche(BaseModel):
    """Une partie de la fiche, envoyée par l'enregistrement automatique."""

    section: str
    nom: str | None = None
    ville: str | None = None
    date_debut: str | None = None
    date_fin: str | None = None
    fin_inconnue: str | None = None
    infos_pratiques: str | None = None
    contact_titulaire: str | None = None
    contact_ddfpt: str | None = None
    contact_professeur_principal: str | None = None
    contact_vie_scolaire: str | None = None


def _aller(chemin: str) -> RedirectResponse:
    return RedirectResponse(chemin, status_code=303)


def _obtenir(session: Session, annee: AnneeScolaire, identifiant: int) -> Etablissement:
    etablissement = etabs.obtenir(session, annee, identifiant)
    if etablissement is None:
        raise HTTPException(status_code=404)
    return etablissement


def _afficher(
    request: Request,
    session: Session,
    annee: AnneeScolaire,
    choisi: Etablissement | None,
    erreurs: dict | None = None,
    valeurs: dict | None = None,
    status_code: int = 200,
):
    fiches = [etabs.fiche(e) for e in etabs.lister(session, annee)]
    if choisi is None and fiches:
        choisi = fiches[0]["etab"]
    return page(
        request,
        "etablissements/page.html",
        {
            "ecran": ECRAN,
            "annee": annee,
            "fiches": fiches,
            "choisi": choisi,
            "fiche": etabs.fiche(choisi) if choisi else None,
            "contacts": etabs.contacts_par_role(choisi) if choisi else {},
            "roles": etabs.ROLES_CONTACT,
            "texte_groupes": etabs.texte_groupes,
            "texte_groupes_saisie": etabs.texte_groupes_saisie,
            "erreurs": erreurs or {},
            "valeurs": valeurs or {},
        },
        status_code=status_code,
    )


@router.get("", response_class=HTMLResponse)
def liste(
    request: Request,
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    return _afficher(request, session, annee, None)


@router.get("/{identifiant}", response_class=HTMLResponse)
def detail(
    request: Request,
    identifiant: int,
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    return _afficher(request, session, annee, _obtenir(session, annee, identifiant))


@router.post("", response_class=HTMLResponse)
def ajouter(
    request: Request,
    nom: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    try:
        etablissement = etabs.ajouter(session, annee, nom)
    except ErreurSaisie as erreur:
        return _afficher(request, session, annee, None, {"ajout": str(erreur)}, {"ajout_nom": nom}, 400)
    return _aller(f"/etablissements/{etablissement.id}?ok=etablissement_ajoute")


@router.post("/{identifiant}/enregistrer", response_class=HTMLResponse)
def enregistrer(
    request: Request,
    identifiant: int,
    formulaire: Annotated[FormulaireFiche, Form()],
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    etablissement = _obtenir(session, annee, identifiant)
    section = formulaire.section
    erreur = None
    try:
        if section == "identite":
            etabs.modifier_identite(session, etablissement, formulaire.nom or "", formulaire.ville or "")
        elif section == "periode":
            etabs.modifier_periode(
                session,
                etablissement,
                formulaire.date_debut or "",
                formulaire.date_fin or "",
                fin_inconnue=formulaire.fin_inconnue == "1",
            )
        elif section == "contacts":
            textes = {
                code: getattr(formulaire, f"contact_{code}")
                for code in etabs.CODES_ROLES
                if getattr(formulaire, f"contact_{code}") is not None
            }
            etabs.modifier_contacts(session, etablissement, textes)
        elif section == "infos":
            etabs.modifier_infos(session, etablissement, formulaire.infos_pratiques or "")
        else:
            raise HTTPException(status_code=400)
    except ErreurSaisie as probleme:
        session.rollback()
        erreur = str(probleme)
    session.refresh(etablissement)

    if request.headers.get("HX-Request") == "true":
        # Réponse partielle : l'état « Enregistré » et, en plus, l'en-tête de la fiche
        # et la carte de la liste, mis à jour (statut, période, nom).
        return page(
            request,
            "etablissements/_enregistrement.html",
            {
                "erreur": erreur,
                "maintenant": datetime.now(),
                "choisi": etablissement,
                "fiche": etabs.fiche(etablissement),
                "f": etabs.fiche(etablissement),
                "oob": True,
            },
        )
    if erreur:
        return _afficher(request, session, annee, etablissement, {section: erreur}, status_code=400)
    return _aller(f"/etablissements/{etablissement.id}?ok=enregistre")


@router.post("/{identifiant}/supprimer")
def supprimer(
    identifiant: int,
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    etabs.supprimer(session, _obtenir(session, annee, identifiant))
    return _aller("/etablissements?ok=etablissement_supprime")


# --- Classes ------------------------------------------------------------------------


@router.post("/{identifiant}/classes", response_class=HTMLResponse)
def ajouter_classe(
    request: Request,
    identifiant: int,
    nom: str = Form(""),
    groupes: str = Form(""),
    salles: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    etablissement = _obtenir(session, annee, identifiant)
    try:
        etabs.ajouter_classe(session, etablissement, nom, groupes, salles)
    except ErreurSaisie as erreur:
        valeurs = {"classe_nom": nom, "classe_groupes": groupes, "classe_salles": salles}
        return _afficher(request, session, annee, etablissement, {"ajout_classe": str(erreur)}, valeurs, 400)
    return _aller(f"/etablissements/{etablissement.id}?ok=classe_ajoutee#classes")


@router.post("/{identifiant}/classes/{classe_id}", response_class=HTMLResponse)
def modifier_classe(
    request: Request,
    identifiant: int,
    classe_id: int,
    nom: str = Form(""),
    groupes: str = Form(""),
    salles: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    etablissement = _obtenir(session, annee, identifiant)
    classe = etabs.obtenir_classe(session, etablissement, classe_id)
    if classe is None:
        raise HTTPException(status_code=404)
    try:
        etabs.modifier_classe(session, classe, nom, groupes, salles)
    except ErreurSaisie as erreur:
        session.rollback()
        return _afficher(request, session, annee, etablissement, {f"classe_{classe_id}": str(erreur)}, status_code=400)
    return _aller(f"/etablissements/{etablissement.id}?ok=classe_modifiee#classes")


@router.post("/{identifiant}/classes/{classe_id}/supprimer")
def supprimer_classe(
    identifiant: int,
    classe_id: int,
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    etablissement = _obtenir(session, annee, identifiant)
    classe = etabs.obtenir_classe(session, etablissement, classe_id)
    if classe is None:
        raise HTTPException(status_code=404)
    etabs.supprimer_classe(session, classe)
    return _aller(f"/etablissements/{etablissement.id}?ok=classe_supprimee#classes")
