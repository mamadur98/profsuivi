"""Tables de la base de données.

Toute modification de ce fichier demande une migration Alembic
(voir CLAUDE.md, section « Base de données »).
"""

from sqlmodel import Field, SQLModel


class AnneeScolaire(SQLModel, table=True):
    """Une année scolaire, par exemple « 2026-2027 ».

    Les données propres à une année (classes, suivi, emploi du temps, cahier de
    textes, calendrier) s'y rattachent. Une année archivée reste consultable en
    lecture seule.
    """

    __tablename__ = "annee_scolaire"

    id: int | None = Field(default=None, primary_key=True)
    libelle: str
    active: bool = False
    archivee: bool = False


class Reglage(SQLModel, table=True):
    """Un réglage de l'application (profil, vocabulaire…), valeur enregistrée en JSON."""

    __tablename__ = "reglage"

    cle: str = Field(primary_key=True)
    valeur: str
