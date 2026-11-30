"""Rendu des pages HTML (gabarits Jinja2)."""

from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.templating import Jinja2Templates

from . import __version__
from .navigation import ECRANS, LOT_NOUVELLE_ANNEE, PARAMETRES, est_actif

DOSSIER_GABARITS = Path(__file__).resolve().parent / "templates"

MOIS_COURTS = (
    "janv.", "févr.", "mars", "avr.", "mai", "juin",
    "juil.", "août", "sept.", "oct.", "nov.", "déc.",
)  # fmt: skip


def date_fr(moment: datetime) -> str:
    """« 30 nov. 2026 à 16 h 05 »."""
    return f"{moment.day} {MOIS_COURTS[moment.month - 1]} {moment.year} à {moment.hour} h {moment.minute:02d}"


def taille_lisible(octets: int) -> str:
    """« 512 octets », « 1,4 Mo »…"""
    if octets < 1024:
        return f"{octets} octets"
    valeur = octets / 1024
    for unite in ("Ko", "Mo", "Go"):
        if valeur < 1024 or unite == "Go":
            break
        valeur /= 1024
    return f"{valeur:.1f} {unite}".replace(".", ",")


gabarits = Jinja2Templates(directory=str(DOSSIER_GABARITS))
gabarits.env.globals.update(
    navigation=ECRANS,
    ecran_parametres=PARAMETRES,
    lot_nouvelle_annee=LOT_NOUVELLE_ANNEE,
    version=__version__,
    est_actif=est_actif,
)
gabarits.env.filters.update(date_fr=date_fr, taille=taille_lisible)


def page(request: Request, gabarit: str, contexte: dict[str, Any] | None = None, status_code: int = 200):
    return gabarits.TemplateResponse(
        request,
        gabarit,
        {"chemin": request.url.path, **(contexte or {})},
        status_code=status_code,
    )
