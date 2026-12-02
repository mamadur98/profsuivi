"""Dépendances FastAPI partagées par les écrans."""

from fastapi import Depends, Request
from sqlmodel import Session

from .db import obtenir_session
from .modeles import AnneeScolaire
from .services.annee import annee_active, demarrage_termine


class DemarrageRequis(Exception):
    """L'assistant de démarrage n'est pas terminé : l'application y renvoie."""


class LectureSeule(Exception):
    """Une année archivée est consultée : rien ne peut y être modifié."""

    def __init__(self, annee: AnneeScolaire) -> None:
        super().__init__(annee.libelle)
        self.annee = annee


def exiger_demarrage(session: Session = Depends(obtenir_session)) -> None:
    if not demarrage_termine(session):
        raise DemarrageRequis()


def annee_affichee(request: Request, session: Session = Depends(obtenir_session)) -> AnneeScolaire:
    """L'année affichée : l'année active, ou l'année archivée que l'on consulte. Pour lire ou exporter."""
    from .services import nouvelle_annee

    consultee = nouvelle_annee.archivee(session, request.cookies.get(nouvelle_annee.COOKIE))
    if consultee is not None:
        return consultee
    annee = annee_active(session)
    if annee is None:
        raise DemarrageRequis()
    return annee


def annee_courante(request: Request, session: Session = Depends(obtenir_session)) -> AnneeScolaire:
    """L'année affichée ; une année archivée est en lecture seule (toute modification est refusée)."""
    from .services import nouvelle_annee

    consultee = nouvelle_annee.archivee(session, request.cookies.get(nouvelle_annee.COOKIE))
    if consultee is not None:
        if request.method not in ("GET", "HEAD"):
            raise LectureSeule(consultee)
        return consultee
    annee = annee_active(session)
    if annee is None:
        raise DemarrageRequis()
    return annee
