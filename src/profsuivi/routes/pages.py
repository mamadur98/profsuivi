"""Écrans du menu. Ceux qui ne sont pas encore construits affichent leur lot à venir."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from ..navigation import ECRANS, Ecran
from ..web import page

router = APIRouter(include_in_schema=False)


def _vue(ecran: Ecran):
    gabarit = "tableau_de_bord.html" if ecran.chemin == "/" else "a_venir.html"

    def vue(request: Request) -> HTMLResponse:
        return page(request, gabarit, {"ecran": ecran, "emplacements": request.app.state.emplacements})

    return vue


for _ecran in ECRANS:
    router.add_api_route(
        _ecran.chemin,
        _vue(_ecran),
        methods=["GET"],
        response_class=HTMLResponse,
        name=f"ecran:{_ecran.chemin}",
    )


@router.get("/charte", response_class=HTMLResponse)
def charte(request: Request) -> HTMLResponse:
    """Tous les composants visuels sur une page, avec des valeurs d'exemple."""
    return page(request, "charte.html")
