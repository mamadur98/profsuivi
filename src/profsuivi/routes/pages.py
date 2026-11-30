"""Tableau de bord et écrans pas encore construits (ils affichent leur lot à venir)."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlmodel import Session

from ..db import obtenir_session
from ..dependances import annee_courante, exiger_demarrage
from ..modeles import AnneeScolaire
from ..navigation import ECRANS, Ecran
from ..services import etablissements
from ..services.annee import lire_profil
from ..web import page

router = APIRouter(include_in_schema=False, dependencies=[Depends(exiger_demarrage)])
libre = APIRouter(include_in_schema=False)  # pages accessibles avant la fin de l'assistant

TABLEAU_DE_BORD = ECRANS[0]


@router.get("/", response_class=HTMLResponse)
def tableau_de_bord(
    request: Request,
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
) -> HTMLResponse:
    fiches = [etablissements.fiche(e) for e in etablissements.lister(session, annee)]
    return page(
        request,
        "tableau_de_bord.html",
        {
            "ecran": TABLEAU_DE_BORD,
            "annee": annee,
            "profil": lire_profil(session),
            "fiches": fiches,
            "principale": fiches[0] if fiches else None,
        },
    )


def _vue_a_venir(ecran: Ecran):
    def vue(request: Request) -> HTMLResponse:
        return page(request, "a_venir.html", {"ecran": ecran})

    return vue


for _ecran in ECRANS:
    if _ecran is not TABLEAU_DE_BORD and not _ecran.construit:
        router.add_api_route(
            _ecran.chemin,
            _vue_a_venir(_ecran),
            methods=["GET"],
            response_class=HTMLResponse,
            name=f"ecran:{_ecran.chemin}",
        )


@libre.get("/charte", response_class=HTMLResponse)
def charte(request: Request) -> HTMLResponse:
    """Tous les composants visuels sur une page, avec des valeurs d'exemple."""
    return page(request, "charte.html")
