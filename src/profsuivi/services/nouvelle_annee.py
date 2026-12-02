"""Nouvelle année (cahier des charges, §4.2) : archiver l'année en cours et repartir de zéro.

L'année archivée garde toutes ses données (établissements, classes, suivi, emploi du temps,
cahier de textes, calendrier) et reste consultable en lecture seule. La nouvelle année démarre
vide : l'assistant de démarrage s'ouvre pour saisir ses établissements et ses classes.

Ce qui est global (bibliothèque, documents générés, référentiels, entreprises, méthodologie) est
gardé, sauf ce que l'utilisateur décoche.
"""

import shutil

from sqlmodel import Session, select

from ..config import Emplacements
from ..modeles import AnneeScolaire, Classe, Contact, DocumentGenere, Dossier, Entreprise, Etablissement, Groupe, Reglage, Seance
from . import bibliotheque as biblio
from . import etablissements as etabs
from . import methodologie, reglages
from .annee import CLE_DEMARRAGE, annee_active, normaliser_libelle_annee
from .erreurs import ErreurSaisie

A_GARDER = {
    "bibliotheque": ("Ma bibliothèque de cours", "séances, dossiers, fichiers importés"),
    "documents": ("Les documents générés", "exercices, fiches, contrôles"),
    "referentiel": ("Le référentiel", "associé d'office à mes nouvelles classes"),
    "entreprises": ("La banque d'entreprises", "réelles et fictives"),
    "methodologie": ("Ma méthodologie de cours", "déroulé type, habitudes, séances modèles"),
}
COOKIE = "profsuivi_annee"  # année archivée consultée (lecture seule)


def annee_suivante(libelle: str) -> str:
    debut, fin = (int(x) for x in libelle.split("-"))
    return f"{debut + 1}-{fin + 1}"


def lister(session: Session) -> list[AnneeScolaire]:
    return sorted(session.exec(select(AnneeScolaire)), key=lambda a: a.libelle, reverse=True)


def archivee(session: Session, identifiant: str | int | None) -> AnneeScolaire | None:
    """L'année archivée désignée par le cookie de consultation, si elle existe."""
    if identifiant is None or not str(identifiant).isdigit():
        return None
    annee = session.get(AnneeScolaire, int(identifiant))
    return annee if annee is not None and annee.archivee and not annee.active else None


def _reprendre(session: Session, ancienne: AnneeScolaire, nouvelle: AnneeScolaire, garder_referentiel: bool) -> None:
    """Recopie établissements et classes (noms, groupes, salles, contacts, infos pratiques), sans leurs données de l'année."""
    for etablissement in etabs.lister(session, ancienne):
        copie = Etablissement(annee_id=nouvelle.id, nom=etablissement.nom, ville=etablissement.ville, infos_pratiques=etablissement.infos_pratiques)
        copie.contacts = [Contact(role=c.role, texte=c.texte) for c in etablissement.contacts]
        copie.classes = [
            Classe(nom=c.nom, salles=c.salles, referentiel_id=c.referentiel_id if garder_referentiel else None,
                   groupes=[Groupe(nom=g.nom, ordre=g.ordre) for g in c.groupes])  # fmt: skip
            for c in etablissement.classes
        ]
        session.add(copie)


def _vider_dossier(dossier) -> None:
    if dossier.exists():
        for element in dossier.iterdir():
            shutil.rmtree(element, ignore_errors=True) if element.is_dir() else element.unlink(missing_ok=True)


def demarrer(
    session: Session, emplacements: Emplacements, libelle: str, garder: set[str], reprendre: bool = False
) -> AnneeScolaire:
    ancienne = annee_active(session)
    if ancienne is None:
        raise ErreurSaisie("Aucune année en cours à archiver.")
    libelle = normaliser_libelle_annee(libelle)
    if any(a.libelle == libelle for a in lister(session)):
        raise ErreurSaisie(f"L'année {libelle} existe déjà. Choisis l'année suivante.", "annee")

    ancienne.active, ancienne.archivee = False, True
    session.add(ancienne)
    nouvelle = AnneeScolaire(libelle=libelle, active=True, zone_vacances=ancienne.zone_vacances)
    session.add(nouvelle)
    session.flush()
    if reprendre:
        _reprendre(session, ancienne, nouvelle, "referentiel" in garder)

    if "bibliotheque" not in garder:
        for seance in session.exec(select(Seance)):
            for fichier in seance.fichiers:
                biblio._effacer_du_disque(emplacements, fichier)
            session.delete(seance)
        for dossier in session.exec(select(Dossier)):
            session.delete(dossier)
    if "documents" not in garder:
        for document in session.exec(select(DocumentGenere)):
            session.delete(document)
        _vider_dossier(emplacements.fichiers / "generes")
    if "entreprises" not in garder:
        for entreprise in session.exec(select(Entreprise)):
            session.delete(entreprise)
    if "methodologie" not in garder and (reglage := session.get(Reglage, methodologie.CLE)):
        session.delete(reglage)
    # Les référentiels restent installés : l'année archivée en a besoin pour rester lisible.
    session.commit()
    reglages.ecrire(session, CLE_DEMARRAGE, False)  # l'assistant s'ouvre pour la nouvelle année
    session.refresh(nouvelle)
    return nouvelle
