"""Base de données SQLite : connexion et mise à jour du schéma (migrations Alembic)."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.script.revision import ResolutionError
from alembic.util.exc import CommandError
from fastapi import Request
from sqlalchemy import event
from sqlalchemy.engine import URL, Engine
from sqlalchemy.exc import DatabaseError
from sqlmodel import Session, create_engine

DOSSIER_MIGRATIONS = Path(__file__).resolve().parent / "migrations"

MESSAGE_VERSION_PLUS_RECENTE = (
    "Ces données ont été enregistrées par une version plus récente de ProfSuivi. "
    "Mets l'application à jour pour les ouvrir."
)


class ErreurBase(Exception):
    """La base ne peut pas être ouverte. Le message s'adresse à l'utilisateur."""


def creer_moteur(chemin: Path) -> Engine:
    moteur = create_engine(
        URL.create("sqlite", database=str(chemin)),
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(moteur, "connect")
    def _activer_cles_etrangeres(connexion_dbapi, _enregistrement):
        curseur = connexion_dbapi.cursor()
        curseur.execute("PRAGMA foreign_keys = ON")
        curseur.close()

    return moteur


def _config_alembic() -> Config:
    config = Config()
    config.set_main_option("script_location", str(DOSSIER_MIGRATIONS).replace("%", "%%"))
    return config


@lru_cache(maxsize=1)
def _scripts() -> ScriptDirectory:
    return ScriptDirectory.from_config(_config_alembic())


def revision_cible() -> str | None:
    """Révision du schéma attendue par cette version du code."""
    return _scripts().get_current_head()


def revision_connue(revision: str) -> bool:
    """Vrai si cette version du code connaît la révision (sinon : données plus récentes)."""
    try:
        return _scripts().get_revision(revision) is not None
    except (CommandError, ResolutionError):
        return False


def revision_courante(moteur: Engine) -> str | None:
    with moteur.connect() as connexion:
        return MigrationContext.configure(connexion).get_current_revision()


def revision_du_fichier(chemin: Path) -> str | None:
    """Révision du schéma d'un fichier de base, lue directement avec sqlite3."""
    with closing(sqlite3.connect(chemin)) as connexion:
        try:
            ligne = connexion.execute("SELECT version_num FROM alembic_version").fetchone()
        except sqlite3.OperationalError:
            return None
    return ligne[0] if ligne else None


def mettre_a_jour_schema(moteur: Engine, revision: str = "head") -> None:
    """Applique les migrations.

    Sous SQLite, certaines migrations recréent une table : les clés étrangères sont
    désactivées le temps de la migration, sinon la suppression de l'ancienne table
    effacerait en cascade les lignes qui en dépendent (les groupes d'une classe…).
    Leur cohérence est vérifiée à la fin.
    """
    config = _config_alembic()
    with moteur.connect() as connexion:
        connexion.exec_driver_sql("PRAGMA foreign_keys = OFF")
        connexion.commit()
        try:
            with connexion.begin():
                config.attributes["connection"] = connexion
                command.upgrade(config, revision)
            incoherences = connexion.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
            connexion.commit()
        finally:
            connexion.exec_driver_sql("PRAGMA foreign_keys = ON")
            connexion.commit()
    if incoherences:
        raise ErreurBase(
            "La mise à jour de la base a laissé des liens incohérents. "
            "Restaure la sauvegarde automatique faite juste avant (écran Paramètres)."
        )


def ouvrir_base(chemin: Path, avant_migration: Callable[[], object] | None = None) -> Engine:
    """Ouvre la base (la crée si besoin) et met son schéma à jour.

    `avant_migration` est appelé avant de migrer une base existante : l'application
    s'en sert pour faire une sauvegarde automatique.
    """
    moteur = creer_moteur(chemin)
    try:
        actuelle = revision_courante(moteur)
    except DatabaseError as erreur:
        moteur.dispose()
        raise ErreurBase(
            f"Le fichier {chemin} n'est pas une base ProfSuivi lisible. Déplace-le ailleurs, "
            "relance ProfSuivi, puis restaure une sauvegarde depuis l'écran Paramètres."
        ) from erreur
    if actuelle == revision_cible():
        return moteur
    if actuelle is not None:
        if not revision_connue(actuelle):
            moteur.dispose()
            raise ErreurBase(MESSAGE_VERSION_PLUS_RECENTE)
        if avant_migration is not None:
            avant_migration()
    mettre_a_jour_schema(moteur)
    return moteur


def obtenir_session(request: Request) -> Iterator[Session]:
    """Dépendance FastAPI : une session sur la base de l'application."""
    with Session(request.app.state.moteur) as session:
        yield session
