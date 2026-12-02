"""Sauvegarde et restauration des données.

Une sauvegarde est un fichier .zip qui contient :
- manifeste.json : application, format, version de ProfSuivi, révision du schéma, date ;
- profsuivi.db : une copie cohérente de la base (API de sauvegarde de SQLite) ;
- fichiers/… : les cours importés, les documents générés et les exports.

La clé API (fichier .env) n'est jamais incluse.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import Engine

from .. import NOM_APPLICATION, __version__, db
from ..config import Emplacements, creer_sous_dossiers

FORMAT = 1
MANIFESTE = "manifeste.json"
BASE = "profsuivi.db"
FICHIERS = "fichiers"
GARDER_AUTOMATIQUES = 10
PREFIXE_AUTO = f"{NOM_APPLICATION}_auto_"
MOTIF_RESTAURATION = "avant-restauration"
MOTIF_MISE_A_JOUR = "avant-mise-a-jour"
MOTIF_NOUVELLE_ANNEE = "avant-nouvelle-annee"
LIBELLES_MOTIFS = {
    MOTIF_NOUVELLE_ANNEE: "Avant la nouvelle année",
    MOTIF_RESTAURATION: "Avant une restauration",
    MOTIF_MISE_A_JOUR: "Avant une mise à jour",
}

MESSAGE_ABIMEE = "La base de données contenue dans cette sauvegarde est abîmée."
MESSAGE_PLUS_RECENTE = (
    "Cette sauvegarde vient d'une version plus récente de ProfSuivi. "
    "Mets d'abord l'application à jour, puis recommence la restauration."
)

_LECTEUR_WINDOWS = re.compile(r"^[A-Za-z]:")
_MOTIF_DANS_NOM = re.compile(
    r"_\d{4}-\d{2}-\d{2}_\d{2}h\d{2}m\d{2}s_(?P<motif>[a-z-]+?)(?:-\d+)?\.zip$"
)


class SauvegardeInvalide(Exception):
    """Le fichier ne peut pas être restauré. Le message s'adresse à l'utilisateur."""


@dataclass(frozen=True)
class InfoSauvegarde:
    chemin: Path
    nom: str
    taille: int
    cree_le: datetime
    motif: str


@dataclass(frozen=True)
class Restauration:
    sauvegarde_auto: Path
    moteur: Engine


# --- Ouverture de la base -------------------------------------------------------


def ouvrir_base_avec_sauvegarde(emplacements: Emplacements) -> Engine:
    """Ouvre la base. Si son schéma doit être mis à jour, fait d'abord une sauvegarde automatique."""
    return db.ouvrir_base(
        emplacements.base,
        avant_migration=lambda: creer_sauvegarde_auto(emplacements, MOTIF_MISE_A_JOUR),
    )


# --- Création -------------------------------------------------------------------


def _ecrire_zip(emplacements: Emplacements, destination: Path) -> None:
    travail = Path(tempfile.mkdtemp(prefix="sauvegarde-", dir=emplacements.temporaire))
    try:
        copie = travail / BASE
        if emplacements.base.exists():
            with (
                closing(sqlite3.connect(emplacements.base)) as source,
                closing(sqlite3.connect(copie)) as cible,
            ):
                source.backup(cible)
        manifeste = {
            "application": NOM_APPLICATION,
            "format": FORMAT,
            "version": __version__,
            "schema": db.revision_du_fichier(copie) if copie.exists() else None,
            "cree_le": datetime.now().isoformat(timespec="seconds"),
        }
        partiel = travail / "sauvegarde.zip"
        with zipfile.ZipFile(partiel, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr(MANIFESTE, json.dumps(manifeste, ensure_ascii=False, indent=2))
            if copie.exists():
                archive.write(copie, BASE)
            for fichier in sorted(emplacements.fichiers.rglob("*")):
                if fichier.is_file() and not fichier.is_symlink():
                    relatif = fichier.relative_to(emplacements.fichiers).as_posix()
                    archive.write(fichier, f"{FICHIERS}/{relatif}")
        partiel.replace(destination)
    finally:
        shutil.rmtree(travail, ignore_errors=True)


def _chemin_libre(dossier: Path, nom: str) -> Path:
    chemin = dossier / f"{nom}.zip"
    numero = 2
    while chemin.exists():
        chemin = dossier / f"{nom}-{numero}.zip"
        numero += 1
    return chemin


def creer_sauvegarde_export(emplacements: Emplacements) -> Path:
    """Crée une sauvegarde à télécharger, dans un dossier temporaire à supprimer après l'envoi."""
    dossier = Path(tempfile.mkdtemp(prefix="export-", dir=emplacements.temporaire))
    chemin = dossier / f"{NOM_APPLICATION}_sauvegarde_{datetime.now():%Y-%m-%d_%Hh%M}.zip"
    _ecrire_zip(emplacements, chemin)
    return chemin


def creer_sauvegarde_auto(emplacements: Emplacements, motif: str) -> Path:
    """Crée une sauvegarde automatique dans sauvegardes/ et ne garde que les plus récentes."""
    emplacements.sauvegardes.mkdir(parents=True, exist_ok=True)
    nom = f"{PREFIXE_AUTO}{datetime.now():%Y-%m-%d_%Hh%Mm%Ss}_{motif}"
    chemin = _chemin_libre(emplacements.sauvegardes, nom)
    _ecrire_zip(emplacements, chemin)
    _elaguer(emplacements)
    return chemin


def _elaguer(emplacements: Emplacements) -> None:
    automatiques = sorted(
        emplacements.sauvegardes.glob(f"{PREFIXE_AUTO}*.zip"),
        key=lambda chemin: (chemin.stat().st_mtime_ns, chemin.name),
        reverse=True,
    )
    for ancienne in automatiques[GARDER_AUTOMATIQUES:]:
        ancienne.unlink(missing_ok=True)


def lister_sauvegardes(emplacements: Emplacements) -> list[InfoSauvegarde]:
    infos = []
    for chemin in emplacements.sauvegardes.glob(f"{NOM_APPLICATION}_*.zip"):
        etat = chemin.stat()
        trouve = _MOTIF_DANS_NOM.search(chemin.name)
        motif = LIBELLES_MOTIFS.get(trouve["motif"], trouve["motif"]) if trouve else "Sauvegarde"
        infos.append(
            InfoSauvegarde(
                chemin=chemin,
                nom=chemin.name,
                taille=etat.st_size,
                cree_le=datetime.fromtimestamp(etat.st_mtime),
                motif=motif,
            )
        )
    return sorted(infos, key=lambda info: (info.cree_le, info.nom), reverse=True)


# --- Vérification -----------------------------------------------------------------


def _nom_autorise(nom: str) -> bool:
    """Refuse les chemins dangereux (absolus, « .. ») et tout ce qui n'est pas attendu."""
    if not nom or nom.startswith("/") or "\\" in nom or _LECTEUR_WINDOWS.match(nom):
        return False
    parties = nom.rstrip("/").split("/")
    if any(partie in ("", ".", "..") for partie in parties):
        return False
    return nom in (MANIFESTE, BASE) or parties[0] == FICHIERS


def verifier(chemin: Path) -> dict:
    """Vérifie qu'un fichier est une sauvegarde ProfSuivi restaurable et renvoie son manifeste."""
    if not zipfile.is_zipfile(chemin):
        raise SauvegardeInvalide(
            "Ce fichier n'est pas une sauvegarde ProfSuivi : ce n'est pas un fichier .zip."
        )
    try:
        with zipfile.ZipFile(chemin) as archive:
            noms = archive.namelist()
            if MANIFESTE not in noms:
                raise SauvegardeInvalide(
                    "Ce fichier .zip n'est pas une sauvegarde ProfSuivi : il ne contient pas de manifeste."
                )
            interdits = [nom for nom in noms if not _nom_autorise(nom)]
            if interdits:
                raise SauvegardeInvalide(
                    f"Cette sauvegarde contient un élément inattendu ({interdits[0]}). "
                    "Elle n'a pas été créée par ProfSuivi : restauration refusée."
                )
            try:
                manifeste = json.loads(archive.read(MANIFESTE).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as erreur:
                raise SauvegardeInvalide("Le manifeste de cette sauvegarde est illisible.") from erreur
            if not isinstance(manifeste, dict) or manifeste.get("application") != NOM_APPLICATION:
                raise SauvegardeInvalide("Ce fichier .zip n'est pas une sauvegarde ProfSuivi.")
            if manifeste.get("format") != FORMAT:
                raise SauvegardeInvalide(
                    "Cette sauvegarde utilise un format que cette version de ProfSuivi ne connaît pas. "
                    "Mets l'application à jour, puis recommence."
                )
            if BASE not in noms:
                raise SauvegardeInvalide("Cette sauvegarde ne contient pas de base de données.")
            schema = manifeste.get("schema")
            if schema is not None and not db.revision_connue(schema):
                raise SauvegardeInvalide(MESSAGE_PLUS_RECENTE)
            if archive.testzip() is not None:
                raise SauvegardeInvalide("Cette sauvegarde est abîmée : un fichier du .zip est illisible.")
    except zipfile.BadZipFile as erreur:
        raise SauvegardeInvalide("Cette sauvegarde est abîmée : le fichier .zip est illisible.") from erreur
    return manifeste


def _verifier_base(chemin: Path) -> None:
    try:
        with closing(sqlite3.connect(chemin)) as connexion:
            resultat = connexion.execute("PRAGMA integrity_check").fetchone()
        revision = db.revision_du_fichier(chemin)
    except sqlite3.DatabaseError as erreur:
        raise SauvegardeInvalide(MESSAGE_ABIMEE) from erreur
    if not resultat or resultat[0] != "ok":
        raise SauvegardeInvalide(MESSAGE_ABIMEE)
    if revision is None:
        raise SauvegardeInvalide("La base contenue dans cette sauvegarde n'est pas une base ProfSuivi.")
    if not db.revision_connue(revision):
        raise SauvegardeInvalide(MESSAGE_PLUS_RECENTE)


# --- Restauration -----------------------------------------------------------------


def _echanger(emplacements: Emplacements, travail: Path) -> None:
    """Met la base et le dossier fichiers/ restaurés à la place des actuels.

    En cas d'échec en cours de route, remet les anciens en place.
    """
    for suffixe in ("-journal", "-wal", "-shm"):
        Path(f"{emplacements.base}{suffixe}").unlink(missing_ok=True)
    anciens = travail / "anciens"
    anciens.mkdir()
    deplaces: list[tuple[Path, Path]] = []
    try:
        for actuel, nouveau in (
            (emplacements.base, travail / BASE),
            (emplacements.fichiers, travail / FICHIERS),
        ):
            if actuel.exists():
                garde = anciens / actuel.name
                actuel.replace(garde)
                deplaces.append((actuel, garde))
            if nouveau.exists():
                nouveau.replace(actuel)
    except OSError:
        for actuel, garde in reversed(deplaces):
            if actuel.is_dir():
                shutil.rmtree(actuel)
            elif actuel.exists():
                actuel.unlink()
            garde.replace(actuel)
        raise


def restaurer(emplacements: Emplacements, chemin_zip: Path, moteur_actuel: Engine | None) -> Restauration:
    """Remplace les données par celles d'une sauvegarde.

    Les données actuelles sont d'abord copiées dans une sauvegarde automatique.
    Renvoie cette sauvegarde et le nouveau moteur de base, à utiliser à la place de l'ancien.
    """
    verifier(chemin_zip)
    travail = Path(tempfile.mkdtemp(prefix="restauration-", dir=emplacements.temporaire))
    try:
        with zipfile.ZipFile(chemin_zip) as archive:
            for info in archive.infolist():
                if info.is_dir() or info.filename == MANIFESTE:
                    continue
                cible = travail.joinpath(*info.filename.split("/"))
                cible.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info) as source, cible.open("wb") as sortie:
                    shutil.copyfileobj(source, sortie)
        _verifier_base(travail / BASE)
        sauvegarde_auto = creer_sauvegarde_auto(emplacements, MOTIF_RESTAURATION)
        if moteur_actuel is not None:
            moteur_actuel.dispose()
        try:
            _echanger(emplacements, travail)
        except OSError as erreur:
            raise SauvegardeInvalide(
                f"La restauration a échoué ({erreur.strerror}). Tes données n'ont pas été modifiées."
            ) from erreur
    finally:
        shutil.rmtree(travail, ignore_errors=True)
    creer_sous_dossiers(emplacements)
    return Restauration(sauvegarde_auto, ouvrir_base_avec_sauvegarde(emplacements))
