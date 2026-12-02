"""Assistant de démarrage : profil, établissements, classes, référentiel et cours.

Chaque étape enregistre aussitôt ce qui est saisi : si l'on quitte l'assistant en
cours de route, il reprend à la première étape incomplète.
"""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from ..db import obtenir_session
from ..modeles import AnneeScolaire
from ..services import etablissements as etabs
from ..services import referentiel as refs
from ..services.annee import (
    annee_active,
    annee_par_defaut,
    demarrage_termine,
    enregistrer_profil,
    lire_profil,
    profil_complet,
    terminer_demarrage,
)
from ..services.erreurs import ErreurSaisie, ErreursSaisie
from ..web import page

router = APIRouter(prefix="/demarrage", include_in_schema=False)

ETAPES = (
    ("profil", "Profil"),
    ("etablissements", "Établissements"),
    ("classes", "Classes"),
    ("referentiel", "Référentiel et cours"),
)
CODES = [code for code, _ in ETAPES]


def _aller(chemin: str) -> RedirectResponse:
    return RedirectResponse(chemin, status_code=303)


def _etape_a_reprendre(session: Session) -> str:
    if not profil_complet(session):
        return "profil"
    annee = annee_active(session)
    if not etabs.lister(session, annee):
        return "etablissements"
    if not etabs.classes_de_l_annee(session, annee):
        return "classes"
    return "referentiel"


def _garde(session: Session, etape: str) -> RedirectResponse | None:
    """Renvoie à l'accueil si l'assistant est fini, ou à l'étape à compléter d'abord."""
    if demarrage_termine(session):
        return _aller("/")
    a_reprendre = _etape_a_reprendre(session)
    if CODES.index(etape) > CODES.index(a_reprendre):
        return _aller(f"/demarrage/{a_reprendre}")
    return None


def _afficher(request: Request, session: Session, etape: str, contexte: dict | None = None, status_code: int = 200):
    annee = annee_active(session)
    fiches = [etabs.fiche(e) for e in etabs.lister(session, annee)] if annee else []
    classes = etabs.classes_de_l_annee(session, annee) if annee else []
    return page(
        request,
        f"demarrage/{etape}.html",
        {
            "etapes": ETAPES,
            "rang": CODES.index(etape),
            "annee": annee,
            "profil": lire_profil(session),
            "fiches": fiches,
            "classes": classes,
            "texte_groupes": etabs.texte_groupes,
            "fournis": refs.fournis(),
            "installes": {r.identifiant: r for r in refs.lister(session)},
            "nouvelle_annee": any(a.archivee for a in session.exec(select(AnneeScolaire))),
            **(contexte or {}),
        },
        status_code=status_code,
    )


@router.get("")
def reprendre(session: Session = Depends(obtenir_session)) -> RedirectResponse:
    if demarrage_termine(session):
        return _aller("/")
    return _aller(f"/demarrage/{_etape_a_reprendre(session)}")


# --- 1. Profil ----------------------------------------------------------------------


@router.get("/profil", response_class=HTMLResponse)
def profil(request: Request, session: Session = Depends(obtenir_session)):
    if redirection := _garde(session, "profil"):
        return redirection
    annee = annee_active(session)
    valeurs = {**lire_profil(session), "annee": annee.libelle if annee else annee_par_defaut()}
    return _afficher(request, session, "profil", {"valeurs": valeurs})


@router.post("/profil", response_class=HTMLResponse)
def enregistrer(
    request: Request,
    nom: str = Form(""),
    matiere: str = Form(""),
    annee: str = Form(""),
    session: Session = Depends(obtenir_session),
):
    if redirection := _garde(session, "profil"):
        return redirection
    try:
        enregistrer_profil(session, nom, matiere, annee)
    except ErreursSaisie as erreur:
        valeurs = {"nom": nom, "matiere": matiere, "annee": annee}
        return _afficher(request, session, "profil", {"valeurs": valeurs, "erreurs": erreur.erreurs}, 400)
    return _aller("/demarrage/etablissements")


# --- 2. Établissements --------------------------------------------------------------


@router.get("/etablissements", response_class=HTMLResponse)
def etablissements(request: Request, session: Session = Depends(obtenir_session)):
    if redirection := _garde(session, "etablissements"):
        return redirection
    return _afficher(request, session, "etablissements")


@router.post("/etablissements", response_class=HTMLResponse)
def ajouter_etablissement(
    request: Request,
    nom: str = Form(""),
    ville: str = Form(""),
    action: str = Form("ajouter"),
    session: Session = Depends(obtenir_session),
):
    if redirection := _garde(session, "etablissements"):
        return redirection
    annee = annee_active(session)
    # « Suivant » avec un nom saisi : on l'ajoute plutôt que de le perdre.
    if action == "ajouter" or nom.strip():
        try:
            etabs.ajouter(session, annee, nom, ville)
        except ErreurSaisie as erreur:
            valeurs = {"nom": nom, "ville": ville}
            return _afficher(request, session, "etablissements", {"valeurs": valeurs, "erreurs": {"nom": str(erreur)}}, 400)
    if action != "suivant":
        return _aller("/demarrage/etablissements")
    if not etabs.lister(session, annee):
        erreurs = {"nom": "Ajoute au moins un établissement pour continuer."}
        return _afficher(request, session, "etablissements", {"erreurs": erreurs}, 400)
    return _aller("/demarrage/classes")


@router.post("/etablissements/{identifiant}/retirer")
def retirer_etablissement(identifiant: int, session: Session = Depends(obtenir_session)):
    if redirection := _garde(session, "etablissements"):
        return redirection
    if etablissement := etabs.obtenir(session, annee_active(session), identifiant):
        etabs.supprimer(session, etablissement)
    return _aller("/demarrage/etablissements")


# --- 3. Classes ---------------------------------------------------------------------


@router.get("/classes", response_class=HTMLResponse)
def classes(request: Request, session: Session = Depends(obtenir_session)):
    if redirection := _garde(session, "classes"):
        return redirection
    return _afficher(request, session, "classes")


@router.post("/classes", response_class=HTMLResponse)
def ajouter_classe(
    request: Request,
    nom: str = Form(""),
    groupes: str = Form(""),
    etablissement_id: int = Form(0),
    action: str = Form("ajouter"),
    session: Session = Depends(obtenir_session),
):
    if redirection := _garde(session, "classes"):
        return redirection
    annee = annee_active(session)
    valeurs = {"nom": nom, "groupes": groupes, "etablissement_id": etablissement_id}
    if action == "ajouter" or nom.strip():
        etablissement = etabs.obtenir(session, annee, etablissement_id)
        try:
            if etablissement is None:
                raise ErreurSaisie("Choisis l'établissement de cette classe.", "etablissement_id")
            etabs.ajouter_classe(session, etablissement, nom, groupes)
        except ErreurSaisie as erreur:
            erreurs = {erreur.champ or "nom": str(erreur)}
            return _afficher(request, session, "classes", {"valeurs": valeurs, "erreurs": erreurs}, 400)
    if action != "suivant":
        return _aller("/demarrage/classes")
    if not etabs.classes_de_l_annee(session, annee):
        erreurs = {"nom": "Ajoute au moins une classe pour continuer."}
        return _afficher(request, session, "classes", {"valeurs": valeurs, "erreurs": erreurs}, 400)
    return _aller("/demarrage/referentiel")


@router.post("/classes/{identifiant}/retirer")
def retirer_classe(identifiant: int, session: Session = Depends(obtenir_session)):
    if redirection := _garde(session, "classes"):
        return redirection
    for classe in etabs.classes_de_l_annee(session, annee_active(session)):
        if classe.id == identifiant:
            etabs.supprimer_classe(session, classe)
    return _aller("/demarrage/classes")


# --- 4. Référentiel et cours --------------------------------------------------------


@router.get("/referentiel", response_class=HTMLResponse)
def referentiel(request: Request, session: Session = Depends(obtenir_session)):
    if redirection := _garde(session, "referentiel"):
        return redirection
    return _afficher(request, session, "referentiel")


@router.post("/referentiel/installer")
def installer_referentiel(identifiant: str = Form(...), session: Session = Depends(obtenir_session)):
    if redirection := _garde(session, "referentiel"):
        return redirection
    try:
        referentiel = refs.installer_fourni(session, identifiant)
    except ErreurSaisie:
        return _aller("/demarrage/referentiel")
    refs.associer_aux_classes_sans_referentiel(session, etabs.classes_de_l_annee(session, annee_active(session)), referentiel)
    return _aller("/demarrage/referentiel")


@router.post("/terminer")
def terminer(session: Session = Depends(obtenir_session)):
    if redirection := _garde(session, "referentiel"):
        return redirection
    terminer_demarrage(session)
    return _aller("/?ok=demarrage_termine")
