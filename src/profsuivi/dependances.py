"""Dépendances FastAPI partagées par les écrans."""

from fastapi import Depends
from sqlmodel import Session

from .db import obtenir_session
from .modeles import AnneeScolaire
from .services.annee import annee_active, demarrage_termine


class DemarrageRequis(Exception):
    """L'assistant de démarrage n'est pas terminé : l'application y renvoie."""


def exiger_demarrage(session: Session = Depends(obtenir_session)) -> None:
    if not demarrage_termine(session):
        raise DemarrageRequis()


def annee_courante(session: Session = Depends(obtenir_session)) -> AnneeScolaire:
    annee = annee_active(session)
    if annee is None:
        raise DemarrageRequis()
    return annee
