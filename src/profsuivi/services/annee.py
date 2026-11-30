"""Profil de l'enseignant, année scolaire active et état de l'assistant de démarrage."""

import re
from datetime import date

from sqlmodel import Session, select

from ..modeles import AnneeScolaire
from . import reglages
from .erreurs import ErreurSaisie, ErreursSaisie

CLE_PROFIL = "profil"
CLE_DEMARRAGE = "demarrage_termine"
LONGUEUR_MAX = 120

_FORMAT_ANNEE = re.compile(r"^\s*(\d{4})\s*[-/–]\s*(\d{4})\s*$")


def annee_par_defaut(aujourd_hui: date | None = None) -> str:
    """L'année scolaire en cours : à partir d'août, c'est la suivante qui commence."""
    jour = aujourd_hui or date.today()
    debut = jour.year if jour.month >= 8 else jour.year - 1
    return f"{debut}-{debut + 1}"


def normaliser_libelle_annee(texte: str) -> str:
    trouve = _FORMAT_ANNEE.match(texte or "")
    if not trouve or int(trouve[2]) != int(trouve[1]) + 1:
        raise ErreurSaisie("Écris l'année scolaire sous la forme 2026-2027.", "annee")
    return f"{trouve[1]}-{trouve[2]}"


def annee_active(session: Session) -> AnneeScolaire | None:
    return session.exec(select(AnneeScolaire).where(AnneeScolaire.active == True)).first()  # noqa: E712


def definir_annee_active(session: Session, libelle: str) -> AnneeScolaire:
    """Crée l'année active, ou renomme celle qui existe déjà."""
    libelle = normaliser_libelle_annee(libelle)
    annee = annee_active(session) or AnneeScolaire(libelle=libelle, active=True)
    annee.libelle = libelle
    session.add(annee)
    session.commit()
    session.refresh(annee)
    return annee


def lire_profil(session: Session) -> dict[str, str]:
    profil = reglages.lire(session, CLE_PROFIL, {}) or {}
    return {"nom": profil.get("nom", ""), "matiere": profil.get("matiere", "")}


def _texte(valeur: str, message_vide: str, champ: str) -> str:
    valeur = " ".join((valeur or "").split())
    if not valeur:
        raise ErreurSaisie(message_vide, champ)
    if len(valeur) > LONGUEUR_MAX:
        raise ErreurSaisie(f"{LONGUEUR_MAX} caractères au maximum.", champ)
    return valeur


def enregistrer_profil(session: Session, nom: str, matiere: str, libelle_annee: str | None = None) -> dict[str, str]:
    """Vérifie tous les champs, puis enregistre le profil (et l'année active si elle est fournie)."""
    profil: dict[str, str] = {}
    erreurs: dict[str, str] = {}
    for champ, valeur, message in (("nom", nom, "Indique ton nom."), ("matiere", matiere, "Indique ta matière.")):
        try:
            profil[champ] = _texte(valeur, message, champ)
        except ErreurSaisie as erreur:
            erreurs[champ] = str(erreur)
    libelle = None
    if libelle_annee is not None:
        try:
            libelle = normaliser_libelle_annee(libelle_annee)
        except ErreurSaisie as erreur:
            erreurs["annee"] = str(erreur)
    if erreurs:
        raise ErreursSaisie(erreurs)
    reglages.ecrire(session, CLE_PROFIL, profil)
    if libelle is not None:
        definir_annee_active(session, libelle)
    return profil


def profil_complet(session: Session) -> bool:
    profil = lire_profil(session)
    return bool(profil["nom"] and profil["matiere"] and annee_active(session))


def demarrage_termine(session: Session) -> bool:
    return bool(reglages.lire(session, CLE_DEMARRAGE, False))


def terminer_demarrage(session: Session) -> None:
    reglages.ecrire(session, CLE_DEMARRAGE, True)
