"""Tables de la base de données.

Toute modification de ce fichier demande une migration Alembic
(voir CLAUDE.md, section « Base de données »).
"""

from datetime import UTC, date, datetime, time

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
    zone_vacances: str = Field(default="", sa_column_kwargs={"server_default": ""})  # A, B ou C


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
    alternance_ab: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})
    premiere_semaine_a: date | None = None  # un jour quelconque de la première semaine A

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
    referentiel_id: int | None = Field(default=None, foreign_key="referentiel.id", ondelete="SET NULL", index=True)
    notes_titulaire: str = Field(default="", sa_column_kwargs={"server_default": ""})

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


# --- Référentiels (globaux : ils survivent au passage à une nouvelle année) ---------


class Referentiel(SQLModel, table=True):
    """Un référentiel de diplôme : blocs → activités → compétences (voir referentiels/FORMAT.md)."""

    __tablename__ = "referentiel"

    id: int | None = Field(default=None, primary_key=True)
    identifiant: str = Field(unique=True)
    nom: str
    intitule: str = ""
    niveau: str = ""
    source: str = ""
    installe_le: datetime = Field(default_factory=lambda: datetime.now(UTC))

    blocs: list["Bloc"] = Relationship(
        back_populates="referentiel",
        cascade_delete=True,
        sa_relationship_kwargs={"order_by": "Bloc.ordre"},
    )


class Bloc(SQLModel, table=True):
    __tablename__ = "bloc"

    id: int | None = Field(default=None, primary_key=True)
    referentiel_id: int = Field(foreign_key="referentiel.id", ondelete="CASCADE", index=True)
    code: str
    intitule: str
    ordre: int = 0
    pole: str = ""
    epreuve_json: str = "null"  # {"code", "intitule", "forme", "coefficient"}
    savoirs_json: str = "[]"  # [{"domaine", "contenu"}]

    referentiel: Referentiel | None = Relationship(back_populates="blocs")
    activites: list["Activite"] = Relationship(
        back_populates="bloc",
        cascade_delete=True,
        sa_relationship_kwargs={"order_by": "Activite.ordre"},
    )


class Activite(SQLModel, table=True):
    """Unité de suivi de la progression (ex. « 2.2 Suivi financier »)."""

    __tablename__ = "activite"

    id: int | None = Field(default=None, primary_key=True)
    bloc_id: int = Field(foreign_key="bloc.id", ondelete="CASCADE", index=True)
    code: str
    intitule: str
    ordre: int = 0
    savoirs_json: str = "[]"

    bloc: Bloc | None = Relationship(back_populates="activites")
    competences: list["Competence"] = Relationship(
        back_populates="activite",
        cascade_delete=True,
        sa_relationship_kwargs={"order_by": "Competence.ordre"},
    )


class Competence(SQLModel, table=True):
    __tablename__ = "competence"

    id: int | None = Field(default=None, primary_key=True)
    activite_id: int = Field(foreign_key="activite.id", ondelete="CASCADE", index=True)
    code: str
    intitule: str
    ordre: int = 0
    indicateurs: str = ""

    activite: Activite | None = Relationship(back_populates="competences")


class SuiviActivite(SQLModel, table=True):
    """Où en est une activité pour un groupe d'une classe (ou la classe entière, si elle n'a pas de groupes).

    statut : a_faire | en_cours | fait_moi | fait_titulaire
    source : manuel | analyse_ia | cahier_textes
    """

    __tablename__ = "suivi_activite"

    id: int | None = Field(default=None, primary_key=True)
    activite_id: int = Field(foreign_key="activite.id", ondelete="CASCADE", index=True)
    classe_id: int = Field(foreign_key="classe.id", ondelete="CASCADE", index=True)
    groupe_id: int | None = Field(default=None, foreign_key="groupe.id", ondelete="CASCADE", index=True)
    statut: str = "a_faire"
    evaluee: bool = False
    source: str = "manuel"
    maj_le: datetime = Field(default_factory=lambda: datetime.now(UTC))


# --- Bibliothèque de cours (globale : elle survit au passage à une nouvelle année) ---


class Dossier(SQLModel, table=True):
    """Un dossier de cours (ex. « Dossier 234 »), souvent rattaché à une activité."""

    __tablename__ = "dossier"

    id: int | None = Field(default=None, primary_key=True)
    numero: str = ""
    intitule: str = ""
    activite_id: int | None = Field(default=None, foreign_key="activite.id", ondelete="SET NULL", index=True)

    seances: list["Seance"] = Relationship(
        back_populates="dossier",
        sa_relationship_kwargs={"order_by": "Seance.numero"},
    )


class Seance(SQLModel, table=True):
    """Une séance préparée : un ou plusieurs fichiers, une durée, une activité."""

    __tablename__ = "seance"

    id: int | None = Field(default=None, primary_key=True)
    dossier_id: int | None = Field(default=None, foreign_key="dossier.id", ondelete="SET NULL", index=True)
    activite_id: int | None = Field(default=None, foreign_key="activite.id", ondelete="SET NULL", index=True)
    numero: int = 1
    titre: str = ""
    duree_min: int = 120
    notes: str = ""
    cree_le: datetime = Field(default_factory=lambda: datetime.now(UTC))

    dossier: Dossier | None = Relationship(back_populates="seances")
    fichiers: list["Fichier"] = Relationship(
        back_populates="seance",
        cascade_delete=True,
        sa_relationship_kwargs={"order_by": "Fichier.id"},
    )


class Fichier(SQLModel, table=True):
    """Un fichier de cours importé (copié dans fichiers/cours/), avec son texte extrait."""

    __tablename__ = "fichier"

    id: int | None = Field(default=None, primary_key=True)
    seance_id: int = Field(foreign_key="seance.id", ondelete="CASCADE", index=True)
    nom: str  # nom d'origine, affiché
    chemin: str  # relatif au dossier fichiers/
    type: str = ""  # docx, pdf, pptx…
    taille: int = 0
    texte_extrait: str = ""
    texte_normalise: str = ""  # minuscules, sans accents : pour la recherche
    texte_lu: bool = False
    importe_le: datetime = Field(default_factory=lambda: datetime.now(UTC))

    seance: Seance | None = Relationship(back_populates="fichiers")


class SeanceCompetence(SQLModel, table=True):
    """Compétences du référentiel travaillées dans une séance."""

    __tablename__ = "seance_competence"

    seance_id: int = Field(foreign_key="seance.id", ondelete="CASCADE", primary_key=True)
    competence_id: int = Field(foreign_key="competence.id", ondelete="CASCADE", primary_key=True)


class StatutSeance(SQLModel, table=True):
    """Où en est une séance pour un groupe (ou la classe entière) : a_faire | en_cours | faite."""

    __tablename__ = "statut_seance"

    id: int | None = Field(default=None, primary_key=True)
    seance_id: int = Field(foreign_key="seance.id", ondelete="CASCADE", index=True)
    classe_id: int = Field(foreign_key="classe.id", ondelete="CASCADE", index=True)
    groupe_id: int | None = Field(default=None, foreign_key="groupe.id", ondelete="CASCADE", index=True)
    statut: str = "a_faire"


# --- Emploi du temps et calendrier (rattachés à l'année) ----------------------------


class Creneau(SQLModel, table=True):
    """Un créneau de l'emploi du temps : jour (0 = lundi), horaires, semaine A, B ou les deux.

    groupe vide : classe entière. type : cours | projet | ap
    """

    __tablename__ = "creneau"

    id: int | None = Field(default=None, primary_key=True)
    classe_id: int = Field(foreign_key="classe.id", ondelete="CASCADE", index=True)
    groupe_id: int | None = Field(default=None, foreign_key="groupe.id", ondelete="CASCADE", index=True)
    jour: int
    heure_debut: time
    heure_fin: time
    semaine: str = "AB"
    type: str = "cours"
    intitule: str = ""
    salle: str = ""


class Periode(SQLModel, table=True):
    """Une période sans cours pour une classe ou un groupe (PFMP, examen blanc, épreuves…)."""

    __tablename__ = "periode"

    id: int | None = Field(default=None, primary_key=True)
    classe_id: int = Field(foreign_key="classe.id", ondelete="CASCADE", index=True)
    groupe_id: int | None = Field(default=None, foreign_key="groupe.id", ondelete="CASCADE", index=True)
    type: str = "pfmp"  # pfmp | examen_blanc | epreuves | autre
    libelle: str = ""
    date_debut: date
    date_fin: date


class JourSansCours(SQLModel, table=True):
    """Vacances scolaires (importées ou saisies) et autres jours sans cours de l'établissement.

    Dates locales incluses : du premier au dernier jour sans cours.
    """

    __tablename__ = "jour_sans_cours"

    id: int | None = Field(default=None, primary_key=True)
    annee_id: int = Field(foreign_key="annee_scolaire.id", ondelete="CASCADE", index=True)
    libelle: str
    date_debut: date
    date_fin: date
    source: str = "manuel"  # officiel | manuel


# --- Cahier de textes (rattaché à l'année, via l'établissement ou la classe) ---------


class OccurrenceSeance(SQLModel, table=True):
    """Une séance de l'emploi du temps à une date donnée, à pointer dans le cahier de textes.

    Les horaires, l'intitulé et le groupe sont recopiés du créneau : l'historique reste juste
    même si l'emploi du temps change ensuite.

    statut : a_valider | faite | annulee
    avancement (faite) : entier | partie | terminee
    motif (annulée) : greve | sortie | examen | absence | pfmp | fermeture | autre
    """

    __tablename__ = "occurrence_seance"
    __table_args__ = (UniqueConstraint("creneau_id", "date_seance", name="uq_occurrence_seance_creneau_date"),)

    id: int | None = Field(default=None, primary_key=True)
    creneau_id: int | None = Field(default=None, foreign_key="creneau.id", ondelete="SET NULL", index=True)
    classe_id: int = Field(foreign_key="classe.id", ondelete="CASCADE", index=True)
    groupe_id: int | None = Field(default=None, foreign_key="groupe.id", ondelete="CASCADE", index=True)
    date_seance: date = Field(index=True)
    heure_debut: time
    heure_fin: time
    type: str = "cours"
    intitule: str = ""
    salle: str = ""
    statut: str = Field(default="a_valider", index=True)
    motif: str = ""
    seance_id: int | None = Field(default=None, foreign_key="seance.id", ondelete="SET NULL", index=True)
    activite_id: int | None = Field(default=None, foreign_key="activite.id", ondelete="SET NULL", index=True)
    avancement: str = ""
    resume: str = ""
    valide_le: datetime | None = None


class EvenementHorsEDT(SQLModel, table=True):
    """Un événement hors emploi du temps : conseil de classe, rattrapage, réunion…

    type : conseil_classe | rattrapage | reunion_parents | remplacement | visite_stage | autre
    """

    __tablename__ = "evenement_hors_edt"

    id: int | None = Field(default=None, primary_key=True)
    etablissement_id: int = Field(foreign_key="etablissement.id", ondelete="CASCADE", index=True)
    classe_id: int | None = Field(default=None, foreign_key="classe.id", ondelete="CASCADE", index=True)
    groupe_id: int | None = Field(default=None, foreign_key="groupe.id", ondelete="CASCADE", index=True)
    type: str = "autre"
    date_evenement: date
    duree_min: int = 60
    compte_dans_heures: bool = False
    note: str = ""
    cree_le: datetime = Field(default_factory=lambda: datetime.now(UTC))


# --- Entreprises et documents générés (globaux : ils survivent à une nouvelle année) ---


class Entreprise(SQLModel, table=True):
    """Une entreprise réelle ou fictive, contexte des documents générés.

    Réelle : seules des informations publiques générales (secteur, activité, organisation) ;
    les chiffres des exercices sont toujours fictifs. Fictive : ses chiffres (donnees_fictives)
    restent les mêmes d'un document à l'autre.
    """

    __tablename__ = "entreprise"

    id: int | None = Field(default=None, primary_key=True)
    nom: str
    reelle: bool = True
    secteur: str = ""
    activite: str = ""
    themes: str = ""  # séparés par des virgules : relation client, stocks, paie…
    regles_chiffres: str = ""
    donnees_fictives: str = ""  # chiffres inventés (texte libre), réutilisés d'un document à l'autre
    fil_rouge: bool = False
    cree_le: datetime = Field(default_factory=lambda: datetime.now(UTC))


class DocumentGenere(SQLModel, table=True):
    """Un document produit par le générateur : sujet (Markdown), sujet B, version adaptée, corrigé.

    type : exercice | fiche | controle | examen
    """

    __tablename__ = "document_genere"

    id: int | None = Field(default=None, primary_key=True)
    type: str = "exercice"
    titre: str = ""
    demande: str = ""
    activite_id: int | None = Field(default=None, foreign_key="activite.id", ondelete="SET NULL", index=True)
    seance_id: int | None = Field(default=None, foreign_key="seance.id", ondelete="SET NULL", index=True)
    entreprise_id: int | None = Field(default=None, foreign_key="entreprise.id", ondelete="SET NULL", index=True)
    parametres_json: str = "{}"
    contenu: str = ""
    contenu_b: str = ""
    adapte: str = ""
    corrige: str = ""
    cree_le: datetime = Field(default_factory=lambda: datetime.now(UTC))
