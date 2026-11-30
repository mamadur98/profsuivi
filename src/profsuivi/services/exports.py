"""Exports PDF : récapitulatif mensuel des heures (lot 5)."""

from datetime import date
from pathlib import Path

from sqlmodel import Session

from .. import format_fr
from ..config import Emplacements
from ..modeles import AnneeScolaire, Etablissement
from . import cahier
from . import calendrier as cal
from .annee import lire_profil
from .pdf import DocumentPDF, nom_de_fichier


def _heures(minutes: int) -> str:
    return format_fr.duree(minutes) if minutes else "0 h"


def _libelle_cle(libelles: dict[str, str], cle: str) -> str:
    return libelles.get(cle, "Sans classe précise" if cle == "autre" else cle)


def recap_mensuel(
    session: Session,
    emplacements: Emplacements,
    annee: AnneeScolaire,
    etablissement: Etablissement,
    mois: str,
    pour: str = cahier.TOUS,
    aujourd_hui: date | None = None,
) -> Path:
    """Le récapitulatif des heures d'un mois : faites, annulées avec motif, hors emploi du temps."""
    debut, fin = cahier.bornes_mois(mois)
    profil = lire_profil(session)
    occurrences = cahier.occurrences(session, etablissement, None, debut, fin, pour)
    evenements = cahier.evenements(session, etablissement, debut, fin, pour)
    heures = cahier.compter_heures(occurrences, evenements)
    libelles = cal.libelles_cles(etablissement)
    pour_texte = dict(cal.choix_pour(etablissement)).get(pour, "")
    noms = cahier.libelles_pour(etablissement)
    classes = " · ".join(c.nom for c in etablissement.classes)

    document = DocumentPDF(
        f"Récapitulatif des heures · {cahier.nom_mois(mois)}",
        entete=f"Récapitulatif des heures · {cahier.nom_mois(mois)} · {etablissement.nom}",
        edite_le=aujourd_hui,
    )
    document.add_page()
    document.titre(
        f"Récapitulatif des heures · {cahier.nom_mois(mois)}",
        surtitre=" · ".join(t for t in (etablissement.nom, classes, pour_texte, f"Année {annee.libelle}") if t),
    )
    enseignant = " · ".join(t for t in (profil["nom"], profil["matiere"]) if t)
    if enseignant:
        document.paragraphe(f"Enseignant : {enseignant}", taille=10, couleur=(91, 97, 110))
    document.paragraphe(f"Du {format_fr.jour(debut)} au {format_fr.jour(fin)}.", taille=10, couleur=(91, 97, 110))
    document.ln(2)

    document.chiffres([
        ("Séances faites (emploi du temps)", _heures(heures.faites)),
        ("Hors emploi du temps, comptées", _heures(heures.hors_edt)),
        ("Total des heures faites", _heures(heures.total)),
        (f"Séances annulées ({heures.nb_annulees})", _heures(heures.annulees)),
    ])  # fmt: skip
    if heures.par_cle:
        document.tableau(
            ["Pour", "Heures faites"],
            [[_libelle_cle(libelles, cle), format_fr.duree(minutes)] for cle, minutes in sorted(heures.par_cle.items(), key=lambda e: _libelle_cle(libelles, e[0]))],
            largeurs=(3, 1),
            alignements=("LEFT", "RIGHT"),
        )
    if heures.nb_a_valider:
        document.paragraphe(
            f"Attention : {heures.nb_a_valider} séance(s) de ce mois ne sont pas encore pointées dans le cahier de textes. "
            "Elles ne sont comptées ni dans les heures faites, ni dans les annulations.",
            taille=9.5,
            couleur=(122, 56, 16),
        )

    faites = [o for o in occurrences if o.statut == cahier.FAITE]
    document.section("Séances faites")
    document.tableau(
        ["Date", "Horaires", "Pour", "Durée", "Ce qui a été fait"],
        [
            [
                cahier.jour_court(o.date_seance), cahier.horaires(o), noms.get((o.classe_id, o.groupe_id), ""), format_fr.duree(cahier.duree(o)),
                " · ".join(t for t in (cahier.ce_qui_a_ete_fait(session, o), o.resume, "en partie" if o.avancement == cahier.PARTIE else "") if t),
            ]
            for o in faites
        ],  # fmt: skip
        largeurs=(14, 16, 14, 10, 46),
        vide="Aucune séance faite ce mois-ci.",
    )

    annulees = [o for o in occurrences if o.statut == cahier.ANNULEE]
    document.section("Séances annulées")
    document.tableau(
        ["Date", "Horaires", "Pour", "Durée", "Motif"],
        [
            [
                cahier.jour_court(o.date_seance), cahier.horaires(o), noms.get((o.classe_id, o.groupe_id), ""), format_fr.duree(cahier.duree(o)),
                " · ".join(t for t in (cahier.MOTIFS.get(o.motif, "Autre"), o.resume) if t),
            ]
            for o in annulees
        ],  # fmt: skip
        largeurs=(14, 16, 14, 10, 46),
        vide="Aucune séance annulée ce mois-ci.",
    )

    document.section("Hors emploi du temps")
    document.tableau(
        ["Date", "Type", "Pour", "Durée", "Compté", "Note"],
        [
            [
                cahier.jour_court(e.date_evenement), cahier.libelle_evenement(e), noms.get((e.classe_id, e.groupe_id), "") if e.classe_id else "",
                format_fr.duree(e.duree_min), "oui" if e.compte_dans_heures else "non", e.note,
            ]
            for e in evenements
        ],  # fmt: skip
        largeurs=(14, 22, 14, 10, 10, 30),
        vide="Aucun événement hors emploi du temps ce mois-ci.",
    )

    nom = nom_de_fichier("Recap_heures", mois, etablissement.nom, pour_texte if pour != cahier.TOUS else "")
    return document.enregistrer(emplacements, nom)
