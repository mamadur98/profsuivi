"""Tables de la base de données.

Toute modification de ce fichier demande une migration Alembic
(voir CLAUDE.md, section « Base de données »).
"""

from datetime import date

from sqlalchemy import UniqueConstraint
from sqlmodel import Field, Relationship, SQLModel

# Noms explicites pour les contraintes : indispensable pour que les futures
# migrations puissent les modifier sous SQLite.
SQLModel.metadata.naming_convention = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class AnneeScolaire(SQLModel, table=True):
    """Une année scolaire, par exemple « 2026-2027 ».

    Les données propres à une année (établissements, classes, suivi, emploi du
    temps, cahier de textes, calendrier) s'y rattachent. Une année archivée
    reste consultable en lecture seule.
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


class Etablissement(SQLModel, table=True):
    """Un établissement où l'on enseigne pendant l'année.

    La période (début, fin) est celle du remplacement ; vide pour un titulaire
    présent toute l'année. Le statut (en cours, à venir, terminé) en découle.
    """

    __tablename__ = "etablissement"

    id: int | None = Field(default=None, primary_key=True)
    annee_id: int = Field(foreign_key="annee_scolaire.id", ondelete="CASCADE", index=True)
    nom: str
    ville: str = ""
    date_debut: date | None = None
    date_fin: date | None = None
    fin_inconnue: bool = False
    infos_pratiques: str = ""

    classes: list["Classe"] = Relationship(
        back_populates="etablissement",
        cascade_delete=True,
        sa_relationship_kwargs={"order_by": "Classe.nom"},
    )
    contacts: list["Contact"] = Relationship(back_populates="etablissement", cascade_delete=True)


class Contact(SQLModel, table=True):
    """Un contact utile d'un établissement, un par rôle (prof titulaire, DDFPT…)."""

    __tablename__ = "contact"
    __table_args__ = (UniqueConstraint("etablissement_id", "role", name="uq_contact_etablissement_role"),)

    id: int | None = Field(default=None, primary_key=True)
    etablissement_id: int = Field(foreign_key="etablissement.id", ondelete="CASCADE", index=True)
    role: str
    texte: str = ""

    etablissement: Etablissement | None = Relationship(back_populates="contacts")


class Classe(SQLModel, table=True):
    """Une classe d'un établissement. Sans groupe, elle est suivie en classe entière."""

    __tablename__ = "classe"

    id: int | None = Field(default=None, primary_key=True)
    etablissement_id: int = Field(foreign_key="etablissement.id", ondelete="CASCADE", index=True)
    nom: str
    salles: str = ""

    etablissement: Etablissement | None = Relationship(back_populates="classes")
    groupes: list["Groupe"] = Relationship(
        back_populates="classe",
        cascade_delete=True,
        sa_relationship_kwargs={"order_by": "Groupe.ordre"},
    )


class Groupe(SQLModel, table=True):
    """Un groupe d'une classe (par exemple P1, P2), dans l'ordre d'affichage."""

    __tablename__ = "groupe"

    id: int | None = Field(default=None, primary_key=True)
    classe_id: int = Field(foreign_key="classe.id", ondelete="CASCADE", index=True)
    nom: str
    ordre: int = 0

    classe: Classe | None = Relationship(back_populates="groupes")
