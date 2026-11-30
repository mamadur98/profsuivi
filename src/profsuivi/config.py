"""Emplacement des données de l'utilisateur.

Le code et les données sont séparés : le code peut être mis à jour ou réinstallé
sans jamais toucher au dossier de données (par défaut ~/ProfSuivi-donnees).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PORT_PAR_DEFAUT = 8000
VARIABLE_DOSSIER = "PROFSUIVI_DONNEES"
NOM_DOSSIER_PAR_DEFAUT = "ProfSuivi-donnees"
SOUS_DOSSIERS_FICHIERS = ("cours", "generes", "exports")

DOSSIER_PAQUET = Path(__file__).resolve().parent


class DossierDonneesInvalide(Exception):
    """Le dossier de données ne peut pas être utilisé. Le message s'adresse à l'utilisateur."""


@dataclass(frozen=True)
class Emplacements:
    """Chemins des données, tous situés dans un seul dossier racine."""

    racine: Path

    @property
    def base(self) -> Path:
        return self.racine / "profsuivi.db"

    @property
    def fichiers(self) -> Path:
        """Cours importés, documents générés et exports PDF."""
        return self.racine / "fichiers"

    @property
    def sauvegardes(self) -> Path:
        """Sauvegardes automatiques (avant une restauration ou une mise à jour)."""
        return self.racine / "sauvegardes"

    @property
    def secrets(self) -> Path:
        """Clé API Claude (lot 8). Jamais incluse dans les sauvegardes."""
        return self.racine / ".env"

    @property
    def temporaire(self) -> Path:
        """Fichiers de travail, vidé à chaque démarrage."""
        return self.racine / "tmp"


def racine_du_code() -> Path:
    """Dossier du code : la racine du dépôt en développement, sinon le paquet installé."""
    depot = DOSSIER_PAQUET.parent.parent
    if DOSSIER_PAQUET.parent.name == "src" and (depot / "pyproject.toml").is_file():
        return depot
    return DOSSIER_PAQUET


def dossier_donnees_par_defaut() -> Path:
    valeur = os.environ.get(VARIABLE_DOSSIER, "").strip()
    if valeur:
        return Path(valeur).expanduser()
    return Path.home() / NOM_DOSSIER_PAR_DEFAUT


def creer_sous_dossiers(emplacements: Emplacements) -> None:
    for nom in SOUS_DOSSIERS_FICHIERS:
        (emplacements.fichiers / nom).mkdir(parents=True, exist_ok=True)
    emplacements.sauvegardes.mkdir(parents=True, exist_ok=True)
    emplacements.temporaire.mkdir(parents=True, exist_ok=True)


def preparer(racine: Path | None = None) -> Emplacements:
    """Vérifie le dossier de données, le crée s'il n'existe pas, et renvoie ses chemins."""
    racine = (Path(racine).expanduser() if racine else dossier_donnees_par_defaut()).resolve()
    code = racine_du_code()
    if racine == code or code in racine.parents:
        raise DossierDonneesInvalide(
            f"Le dossier de données ({racine}) ne doit pas se trouver dans le dossier du code "
            f"({code}) : une mise à jour de l'application pourrait l'effacer."
        )
    if racine.exists() and not racine.is_dir():
        raise DossierDonneesInvalide(f"{racine} existe déjà, mais ce n'est pas un dossier.")
    emplacements = Emplacements(racine)
    try:
        creer_sous_dossiers(emplacements)
    except OSError as erreur:
        raise DossierDonneesInvalide(
            f"Impossible de créer le dossier de données {racine} : {erreur.strerror}."
        ) from erreur
    return emplacements
