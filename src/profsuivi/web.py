"""Rendu des pages HTML (gabarits Jinja2) et messages de confirmation."""

from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.templating import Jinja2Templates

from . import __version__, format_fr
from .navigation import ECRANS, LOT_NOUVELLE_ANNEE, PARAMETRES, est_actif

DOSSIER_GABARITS = Path(__file__).resolve().parent / "templates"

# Messages affichés après une action, choisis par le paramètre « ?ok=… » de l'adresse.
MESSAGES: dict[str, tuple[str, str]] = {
    "restauration_ok": ("Sauvegarde restaurée", "Tes données ont été remplacées par celles de la sauvegarde."),
    "profil_enregistre": ("Profil enregistré", ""),
    "demarrage_termine": ("C'est prêt !", "Ton année est configurée. Les autres écrans arrivent au fil des lots."),
    "etablissement_ajoute": ("Établissement ajouté", "Complète sa fiche : période, classes, contacts, infos pratiques."),
    "etablissement_supprime": ("Établissement supprimé", ""),
    "classe_ajoutee": ("Classe ajoutée", ""),
    "classe_modifiee": ("Classe modifiée", ""),
    "classe_supprimee": ("Classe supprimée", ""),
    "enregistre": ("Modifications enregistrées", ""),
    "referentiel_installe": ("Référentiel installé", "Il est associé aux classes qui n'avaient pas encore de référentiel."),
    "referentiel_associe": ("Référentiel associé à la classe", ""),
    "referentiel_supprime": ("Référentiel supprimé", ""),
}

gabarits = Jinja2Templates(directory=str(DOSSIER_GABARITS))
gabarits.env.globals.update(
    navigation=ECRANS,
    ecran_parametres=PARAMETRES,
    lot_nouvelle_annee=LOT_NOUVELLE_ANNEE,
    version=__version__,
    est_actif=est_actif,
)
gabarits.env.filters.update(
    date_fr=format_fr.date_heure,
    jour=format_fr.jour,
    heure=format_fr.heure,
    taille=format_fr.taille,
)


def page(request: Request, gabarit: str, contexte: dict[str, Any] | None = None, status_code: int = 200):
    complet = {
        "chemin": request.url.path,
        "flash": MESSAGES.get(request.query_params.get("ok", "")),
        "erreurs": {},
        "valeurs": {},
        **(contexte or {}),
    }
    return gabarits.TemplateResponse(request, gabarit, complet, status_code=status_code)
