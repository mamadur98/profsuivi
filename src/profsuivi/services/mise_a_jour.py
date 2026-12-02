"""Mises à jour (cahier des charges, §8.3) : comparer la version installée avec la dernière version
publiée sur GitHub, puis installer la nouvelle version sans toucher aux données.

Étapes d'une mise à jour : sauvegarde automatique des données, téléchargement de la nouvelle
version, remplacement du code, installation des composants (`uv sync`). La base est migrée au
prochain démarrage (avec, là aussi, une sauvegarde automatique).

Le dépôt GitHub est lu dans la variable PROFSUIVI_DEPOT (« compte/profsuivi »), sinon dans le
fichier `.profsuivi-installation` écrit par le script d'installation. Une copie de développement
(dépôt Git) ne se met pas à jour ainsi : on y utilise git.
"""

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .. import __version__
from ..config import Emplacements, racine_du_code
from . import reseau
from .sauvegarde import MOTIF_MISE_A_JOUR, creer_sauvegarde_auto

VARIABLE_DEPOT = "PROFSUIVI_DEPOT"
MARQUEUR = ".profsuivi-installation"  # écrit par install.sh / install.ps1 : {"depot": "compte/profsuivi"}
_DEPOT_VALIDE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
# Ce qui, dans le dossier d'installation, appartient à l'utilisateur ou à l'outil : jamais remplacé.
GARDES = {".venv", MARQUEUR, ".env"}


class ErreurMiseAJour(Exception):
    """La mise à jour n'a pas pu se faire. Le message s'adresse à l'utilisateur."""


@dataclass(frozen=True)
class Version:
    numero: str
    archive: str  # adresse du .zip de cette version
    notes: str = ""


def lire_version(texte: str) -> tuple[int, ...]:
    """« v1.2.0 » → (1, 2, 0) ; les parties non numériques sont ignorées."""
    return tuple(int(x) for x in re.findall(r"\d+", (texte or "").split("-")[0])[:3]) or (0,)


def plus_recente(disponible: str, installee: str = __version__) -> bool:
    return lire_version(disponible) > lire_version(installee)


def dossier_installation() -> Path | None:
    """Le dossier où ProfSuivi a été installé par le script, ou None (copie de développement)."""
    racine = racine_du_code()
    return racine if (racine / MARQUEUR).is_file() else None


def depot() -> str:
    valeur = os.environ.get(VARIABLE_DEPOT, "").strip()
    if not valeur and (dossier := dossier_installation()):
        try:
            valeur = str(json.loads((dossier / MARQUEUR).read_text(encoding="utf-8")).get("depot", ""))
        except (OSError, ValueError):
            valeur = ""
    return valeur if _DEPOT_VALIDE.match(valeur or "") else ""


def _lire_json(url: str) -> dict:
    requete = urllib.request.Request(url, headers={"User-Agent": "ProfSuivi", "Accept": "application/vnd.github+json"})
    try:
        with reseau.ouvrir(requete, timeout=15) as reponse:
            return json.load(reponse)
    except urllib.error.HTTPError as erreur:
        if erreur.code == 404:
            raise ErreurMiseAJour("Aucune version publiée n'a été trouvée sur le dépôt.") from erreur
        raise ErreurMiseAJour(f"Le dépôt a répondu par une erreur ({erreur.code}). Réessaie plus tard.") from erreur
    except (OSError, ValueError) as erreur:
        raise ErreurMiseAJour("Impossible de vérifier les mises à jour (pas de connexion Internet ?).") from erreur


def derniere_version(nom_depot: str | None = None) -> Version:
    nom_depot = nom_depot or depot()
    if not nom_depot:
        raise ErreurMiseAJour("Cette copie de ProfSuivi n'est reliée à aucun dépôt publié : les mises à jour automatiques ne sont pas disponibles.")
    donnees = _lire_json(f"https://api.github.com/repos/{nom_depot}/releases/latest")
    numero, archive = str(donnees.get("tag_name", "")), str(donnees.get("zipball_url", ""))
    if not numero or not archive.startswith("https://"):
        raise ErreurMiseAJour("La dernière version publiée est incomplète.")
    return Version(numero.lstrip("v"), archive, str(donnees.get("body", ""))[:2000])


def _telecharger(url: str, destination: Path) -> None:
    requete = urllib.request.Request(url, headers={"User-Agent": "ProfSuivi"})
    try:
        with reseau.ouvrir(requete, timeout=120) as reponse, destination.open("wb") as sortie:
            shutil.copyfileobj(reponse, sortie)
    except OSError as erreur:
        raise ErreurMiseAJour("Le téléchargement de la nouvelle version a échoué. Réessaie plus tard.") from erreur


def _extraire(archive: Path, dossier: Path) -> Path:
    """Décompresse l'archive et renvoie le dossier qui contient pyproject.toml."""
    with zipfile.ZipFile(archive) as zip_:
        for nom in zip_.namelist():
            chemin = (dossier / nom).resolve()
            if dossier.resolve() not in chemin.parents and chemin != dossier.resolve():
                raise ErreurMiseAJour("L'archive téléchargée est invalide.")
        zip_.extractall(dossier)
    candidats = [p.parent for p in dossier.glob("*/pyproject.toml")] + [p.parent for p in dossier.glob("pyproject.toml")]
    if not candidats:
        raise ErreurMiseAJour("L'archive téléchargée ne contient pas ProfSuivi.")
    return candidats[0]


def remplacer_le_code(source: Path, installation: Path) -> None:
    """Remplace le code installé par celui de source, sans toucher à .venv ni au marqueur."""
    for element in installation.iterdir():
        if element.name in GARDES:
            continue
        shutil.rmtree(element) if element.is_dir() else element.unlink()
    for element in source.iterdir():
        if element.name in GARDES:
            continue
        cible = installation / element.name
        shutil.copytree(element, cible) if element.is_dir() else shutil.copy2(element, cible)


def installer(emplacements: Emplacements, version: Version | None = None) -> str:
    """Installe la dernière version. Renvoie le numéro installé. ProfSuivi doit ensuite être relancé."""
    installation = dossier_installation()
    if installation is None:
        raise ErreurMiseAJour("Cette copie de ProfSuivi est une copie de développement : mets-la à jour avec git.")
    version = version or derniere_version()
    if not plus_recente(version.numero):
        raise ErreurMiseAJour(f"Tu as déjà la dernière version ({__version__}).")
    creer_sauvegarde_auto(emplacements, MOTIF_MISE_A_JOUR)
    travail = emplacements.temporaire / "mise-a-jour"
    shutil.rmtree(travail, ignore_errors=True)
    travail.mkdir(parents=True)
    try:
        archive = travail / "profsuivi.zip"
        _telecharger(version.archive, archive)
        source = _extraire(archive, travail / "contenu")
        remplacer_le_code(source, installation)
        uv = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
        resultat = subprocess.run([uv, "sync", "--no-dev", "--quiet"], cwd=installation, capture_output=True, text=True, timeout=600)
        if resultat.returncode != 0:
            raise ErreurMiseAJour("Les composants de la nouvelle version n'ont pas pu être installés. Relance la commande d'installation.")
    finally:
        shutil.rmtree(travail, ignore_errors=True)
    return version.numero
