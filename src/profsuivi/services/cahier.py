"""Cahier de textes : séances à valider, faites ou annulées, événements hors emploi du temps.

Règles (cahier des charges, §4.7 et §6) :
- les séances à valider sont les séances passées de l'emploi du temps (sans les vacances, les
  jours fériés ni les périodes comme les PFMP qui concernent le groupe), pas encore pointées ;
  elles sont générées automatiquement à partir des créneaux ;
- heures faites = séances « faites » + événements hors emploi du temps cochés « compter dans
  mes heures » ;
- « activité terminée » fait passer l'activité à « Fait (moi) » dans le suivi, pour le groupe.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time

from sqlmodel import Session, col, select

from .. import format_fr
from ..modeles import (
    Activite,
    AnneeScolaire,
    Bloc,
    Classe,
    Creneau,
    Etablissement,
    EvenementHorsEDT,
    OccurrenceSeance,
    Referentiel,
    Seance,
)
from . import bibliotheque as biblio
from . import calendrier as cal
from . import etablissements as etabs
from . import suivi
from .erreurs import ErreurSaisie

A_VALIDER, FAITE, ANNULEE = "a_valider", "faite", "annulee"
STATUTS = {A_VALIDER: "À valider", FAITE: "Faite", ANNULEE: "Annulée"}

ENTIER, PARTIE, TERMINEE = "entier", "partie", "terminee"
AVANCEMENTS = {ENTIER: "Séance faite en entier", PARTIE: "Faite en partie (à finir)", TERMINEE: "Activité terminée"}

MOTIFS = {
    "greve": "Grève",
    "sortie": "Sortie scolaire",
    "examen": "Examen blanc / CCF",
    "absence": "Absence de ma part",
    "pfmp": "Élèves en PFMP",
    "fermeture": "Fermeture de l'établissement",
    "autre": "Autre",
}

# code : (libellé, compté dans mes heures par défaut)
TYPES_EVENEMENT = {
    "conseil_classe": ("Conseil de classe", False),
    "rattrapage": ("Rattrapage de cours", True),
    "reunion_parents": ("Réunion parents-profs", False),
    "remplacement": ("Remplacement ponctuel", True),
    "visite_stage": ("Visite de stage (PFMP)", True),
    "autre": ("Autre", False),
}

TOUS = "tous"


# --- Génération des séances à valider -----------------------------------------------


def _est_passee(jour: date, creneau: Creneau, maintenant: datetime) -> bool:
    """Une séance est passée dès que son créneau est terminé."""
    return jour < maintenant.date() or (jour == maintenant.date() and creneau.heure_fin <= maintenant.time())


def _recopier(occurrence: OccurrenceSeance, creneau: Creneau) -> None:
    occurrence.classe_id, occurrence.groupe_id = creneau.classe_id, creneau.groupe_id
    occurrence.heure_debut, occurrence.heure_fin = creneau.heure_debut, creneau.heure_fin
    occurrence.type, occurrence.intitule, occurrence.salle = creneau.type, creneau.intitule, creneau.salle


def seances_attendues(session: Session, annee: AnneeScolaire, etablissement: Etablissement, maintenant: datetime) -> dict[tuple[int, date], Creneau]:
    """Les séances passées de l'emploi du temps qui ont eu lieu : {(créneau, date): créneau}."""
    debut, fin = cal.bornes_remplacement(session, annee, etablissement)
    fin = min(fin, maintenant.date())
    if fin < debut:
        return {}
    passages = cal.parcourir(
        cal.creneaux_etablissement(session, etablissement),
        debut,
        fin,
        cal.ensemble_off(session, annee),
        cal.periodes_etablissement(session, etablissement),
        etablissement.premiere_semaine_a if etablissement.alternance_ab else None,
    )
    return {(p.creneau.id, p.jour): p.creneau for p in passages if p.a_lieu and _est_passee(p.jour, p.creneau, maintenant)}


def occurrences_des_classes(session: Session, classes: Iterable[Classe]) -> list[OccurrenceSeance]:
    ids = [c.id for c in classes]
    if not ids:
        return []
    return list(session.exec(select(OccurrenceSeance).where(col(OccurrenceSeance.classe_id).in_(ids))))


def synchroniser(session: Session, annee: AnneeScolaire, maintenant: datetime | None = None) -> int:
    """Met les séances à valider en accord avec l'emploi du temps et le calendrier.

    Crée les séances passées qui manquent ; retire celles, encore à valider, qui n'ont plus
    lieu d'être (créneau supprimé, vacances ou PFMP ajoutées ensuite). Les séances déjà
    pointées (faites ou annulées) sont toujours gardées. Renvoie le nombre de changements.
    """
    if annee.archivee:
        return 0  # une année archivée ne bouge plus
    maintenant = maintenant or datetime.now()
    changements = 0
    for etablissement in etabs.lister(session, annee):
        attendues = seances_attendues(session, annee, etablissement, maintenant)
        existantes = {}
        for occurrence in occurrences_des_classes(session, etablissement.classes):
            cle = (occurrence.creneau_id, occurrence.date_seance)
            if occurrence.statut == A_VALIDER and (occurrence.creneau_id is None or cle not in attendues):
                session.delete(occurrence)
                changements += 1
            elif occurrence.creneau_id is not None:
                existantes[cle] = occurrence
        for (creneau_id, jour), creneau in attendues.items():
            occurrence = existantes.get((creneau_id, jour))
            if occurrence is None:
                occurrence = OccurrenceSeance(creneau_id=creneau_id, classe_id=creneau.classe_id, date_seance=jour,
                                              heure_debut=creneau.heure_debut, heure_fin=creneau.heure_fin)  # fmt: skip
                _recopier(occurrence, creneau)
                session.add(occurrence)
                changements += 1
            elif occurrence.statut == A_VALIDER and (
                (occurrence.heure_debut, occurrence.heure_fin, occurrence.intitule, occurrence.salle, occurrence.groupe_id, occurrence.type)
                != (creneau.heure_debut, creneau.heure_fin, creneau.intitule, creneau.salle, creneau.groupe_id, creneau.type)
            ):
                _recopier(occurrence, creneau)
                session.add(occurrence)
                changements += 1
    if changements:
        session.commit()
    return changements


def _classes_annee_ids(session: Session, annee: AnneeScolaire) -> list[int]:
    return [c.id for c in etabs.classes_de_l_annee(session, annee)]


def nombre_a_valider(session: Session, annee: AnneeScolaire) -> int:
    ids = _classes_annee_ids(session, annee)
    if not ids:
        return 0
    return len(session.exec(select(OccurrenceSeance.id).where(col(OccurrenceSeance.classe_id).in_(ids), OccurrenceSeance.statut == A_VALIDER)).all())


def _ordre(occurrence: OccurrenceSeance) -> tuple:
    return (occurrence.date_seance, occurrence.heure_debut, occurrence.id or 0)


def filtre_pour(etablissement: Etablissement, pour: str | None) -> Callable[[int | None, int | None], bool]:
    """Le filtre « pour » : TOUS, « c:<classe> » (la classe et ses groupes) ou « g:<groupe> »
    (le groupe et les séances en classe entière de sa classe). Renvoie f(classe_id, groupe_id)."""
    genre, _, identifiant = (pour or TOUS).partition(":")
    if genre == "c":
        return lambda classe_id, groupe_id: str(classe_id) == identifiant
    if genre == "g":
        classe_du_groupe = next((c.id for c in etablissement.classes for g in c.groupes if str(g.id) == identifiant), None)
        return lambda classe_id, groupe_id: str(groupe_id) == identifiant or (
            groupe_id is None and classe_id is not None and classe_id == classe_du_groupe
        )
    return lambda classe_id, groupe_id: True


def occurrences(
    session: Session,
    etablissement: Etablissement,
    statuts: Iterable[str] | None = None,
    debut: date | None = None,
    fin: date | None = None,
    pour: str = TOUS,
) -> list[OccurrenceSeance]:
    """Les séances d'un établissement, dans l'ordre chronologique, filtrées si besoin."""
    statuts = set(statuts) if statuts is not None else None
    garde = filtre_pour(etablissement, pour)
    resultat = [
        o for o in occurrences_des_classes(session, etablissement.classes)
        if (statuts is None or o.statut in statuts)
        and (debut is None or o.date_seance >= debut)
        and (fin is None or o.date_seance <= fin)
        and garde(o.classe_id, o.groupe_id)
    ]  # fmt: skip
    return sorted(resultat, key=_ordre)


# --- Libellés -----------------------------------------------------------------------


def libelles_pour(etablissement: Etablissement) -> dict[tuple[int, int | None], str]:
    """{(classe, groupe): « P1 », « Classe entière »…}, précédé du nom de la classe s'il y en a plusieurs."""
    plusieurs = len(etablissement.classes) > 1
    libelles = {}
    for classe in etablissement.classes:
        prefixe = f"{classe.nom} · " if plusieurs else ""
        libelles[(classe.id, None)] = f"{prefixe}Classe entière"
        for groupe in classe.groupes:
            libelles[(classe.id, groupe.id)] = f"{prefixe}{groupe.nom}"
    return libelles


def horaires(occurrence: OccurrenceSeance) -> str:
    return f"{cal.ecrire_heure(occurrence.heure_debut)} – {cal.ecrire_heure(occurrence.heure_fin)}"


def duree(occurrence: OccurrenceSeance) -> int:
    return (occurrence.heure_fin.hour * 60 + occurrence.heure_fin.minute) - (occurrence.heure_debut.hour * 60 + occurrence.heure_debut.minute)


def jour_court(jour: date) -> str:
    """« Lun. 11 janv. »"""
    noms = ("Lun.", "Mar.", "Mer.", "Jeu.", "Ven.", "Sam.", "Dim.")
    return f"{noms[jour.weekday()]} {jour.day} {format_fr.MOIS_COURTS[jour.month - 1]}"


def jour_long(jour: date) -> str:
    """« Lundi 11 janvier 2027 »"""
    noms = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche")
    return f"{noms[jour.weekday()]} {format_fr.jour(jour)}"


def ce_qui_a_ete_fait(session: Session, occurrence: OccurrenceSeance) -> str:
    """« Activité 2.1 · Séance 2 · Les stocks », pour l'historique."""
    morceaux = []
    activite = session.get(Activite, occurrence.activite_id) if occurrence.activite_id else None
    seance = session.get(Seance, occurrence.seance_id) if occurrence.seance_id else None
    if activite:
        morceaux.append(f"Activité {activite.code}")
    if seance:
        morceaux.append(biblio.libelle_seance(seance))
    return " · ".join(morceaux) or occurrence.intitule


# --- Choix de la séance faite -------------------------------------------------------


@dataclass
class GroupeOptions:
    libelle: str
    options: list[tuple[str, str]] = field(default_factory=list)  # (valeur, libellé)


def options_seances(session: Session, classe: Classe) -> list[GroupeOptions]:
    """Ce qu'on peut choisir comme séance faite : pour chaque activité du référentiel de la classe,
    « l'activité, sans séance précise » puis ses séances de la bibliothèque ; enfin les autres séances."""
    referentiel = session.get(Referentiel, classe.referentiel_id) if classe.referentiel_id else None
    seances = list(session.exec(select(Seance)))
    par_activite: dict[int | None, list[Seance]] = {}
    for seance in seances:
        par_activite.setdefault(seance.activite_id, []).append(seance)

    def cle(s: Seance):
        return (biblio.libelle_dossier(s.dossier) if s.dossier else "", s.numero, s.id)

    def option(s: Seance) -> tuple[str, str]:
        prefixe = f"{biblio.libelle_dossier(s.dossier)} · " if s.dossier else ""
        return (f"s:{s.id}", f"{prefixe}{biblio.libelle_seance(s)}")

    groupes = []
    vues: set[int] = set()
    if referentiel:
        for activite in suivi.activites(referentiel):
            vues.add(activite.id)
            groupe = GroupeOptions(f"{activite.code} · {activite.intitule}", [(f"a:{activite.id}", f"Activité {activite.code}, sans séance précise")])
            groupe.options += [option(s) for s in sorted(par_activite.get(activite.id, []), key=cle)]
            groupes.append(groupe)
    autres = [s for activite_id, liste in par_activite.items() if activite_id not in vues for s in liste]
    if autres:
        groupes.append(GroupeOptions("Autres séances de la bibliothèque", [option(s) for s in sorted(autres, key=cle)]))
    return groupes


def lire_choix(session: Session, choix: str) -> tuple[Seance | None, Activite | None]:
    """« s:12 » (une séance de la bibliothèque) ou « a:3 » (une activité, sans séance précise)."""
    genre, _, identifiant = (choix or "").partition(":")
    if not identifiant.isdigit():
        return None, None
    if genre == "s":
        seance = session.get(Seance, int(identifiant))
        activite = session.get(Activite, seance.activite_id) if seance and seance.activite_id else None
        return seance, activite
    if genre == "a":
        return None, session.get(Activite, int(identifiant))
    return None, None


def choix_de(occurrence: OccurrenceSeance) -> str:
    if occurrence.seance_id:
        return f"s:{occurrence.seance_id}"
    if occurrence.activite_id:
        return f"a:{occurrence.activite_id}"
    return ""


def _seance_suivante(session: Session, seance: Seance) -> Seance | None:
    """La séance qui suit dans le même dossier (ou la même activité, sans dossier)."""
    requete = select(Seance).where(Seance.numero > seance.numero, Seance.id != seance.id)
    if seance.dossier_id:
        requete = requete.where(Seance.dossier_id == seance.dossier_id)
    elif seance.activite_id:
        requete = requete.where(Seance.activite_id == seance.activite_id, col(Seance.dossier_id).is_(None))
    else:
        return None
    return session.exec(requete.order_by(Seance.numero, Seance.id)).first()


def proposition(session: Session, occurrence: OccurrenceSeance) -> str:
    """La séance prévue, d'après la dernière séance faite par le même groupe sur ce type de créneau :
    la même si elle a été faite en partie, sinon la suivante du dossier."""
    precedentes = session.exec(
        select(OccurrenceSeance).where(
            OccurrenceSeance.classe_id == occurrence.classe_id,
            OccurrenceSeance.groupe_id == occurrence.groupe_id if occurrence.groupe_id is not None else col(OccurrenceSeance.groupe_id).is_(None),
            OccurrenceSeance.type == occurrence.type,
            OccurrenceSeance.statut == FAITE,
            OccurrenceSeance.date_seance <= occurrence.date_seance,
            OccurrenceSeance.id != occurrence.id,
        )
    ).all()
    precedentes = [o for o in precedentes if (o.seance_id or o.activite_id) and _ordre(o) < _ordre(occurrence)]
    if not precedentes:
        return ""
    derniere = max(precedentes, key=_ordre)
    seance = session.get(Seance, derniere.seance_id) if derniere.seance_id else None
    if seance is not None:
        if derniere.avancement == PARTIE:
            return f"s:{seance.id}"
        suivante = _seance_suivante(session, seance)
        if suivante is not None:
            return f"s:{suivante.id}"
    if derniere.activite_id and derniere.avancement != TERMINEE:
        return f"a:{derniere.activite_id}"
    return ""


# --- Pointage -----------------------------------------------------------------------


def _texte(valeur: str, maximum: int = 300) -> str:
    return " ".join((valeur or "").split())[:maximum]


def _groupes_concernes(classe: Classe, groupe_id: int | None) -> list[int | None]:
    """Une séance d'un groupe concerne ce groupe ; une séance en classe entière, tous ses groupes."""
    if groupe_id is not None:
        return [groupe_id]
    return [g.id for g in classe.groupes] or [None]


def _activite_de_la_classe(session: Session, classe: Classe, activite: Activite | None) -> bool:
    if activite is None or classe.referentiel_id is None:
        return False
    bloc = session.get(Bloc, activite.bloc_id)
    return bloc is not None and bloc.referentiel_id == classe.referentiel_id


def _mettre_a_jour_suivi(session: Session, classe: Classe, occurrence: OccurrenceSeance, seance: Seance | None, activite: Activite | None) -> None:
    """Effets d'une séance faite : statut de la séance dans la bibliothèque, et suivi de l'activité."""
    groupes = _groupes_concernes(classe, occurrence.groupe_id)
    if seance is not None:
        for groupe_id in groupes:
            biblio.definir_statut(session, seance, classe.id, groupe_id, biblio.EN_COURS if occurrence.avancement == PARTIE else biblio.FAITE)
    if not _activite_de_la_classe(session, classe, activite):
        return
    for groupe_id in groupes:
        vue = groupe_id if groupe_id is not None else suivi.VUE_CLASSE
        actuel = suivi.etats(session, classe, vue, [activite])[activite.id]
        if occurrence.avancement == TERMINEE:
            if actuel.statut != suivi.FAIT_MOI:
                suivi.definir(session, classe, activite, vue, statut=suivi.FAIT_MOI, source="cahier_textes")
        elif actuel.statut == suivi.A_FAIRE:
            suivi.definir(session, classe, activite, vue, statut=suivi.EN_COURS, source="cahier_textes")


def marquer_faite(session: Session, occurrence: OccurrenceSeance, choix: str, avancement: str, resume: str) -> None:
    seance, activite = lire_choix(session, choix)
    if avancement not in AVANCEMENTS:
        avancement = ENTIER
    if avancement == TERMINEE and activite is None:
        raise ErreurSaisie("Choisis la séance ou l'activité faite : c'est elle qui sera notée terminée dans le suivi.", "seance")
    occurrence.statut, occurrence.motif = FAITE, ""
    occurrence.seance_id = seance.id if seance else None
    occurrence.activite_id = activite.id if activite else None
    occurrence.avancement = avancement
    occurrence.resume = _texte(resume)
    occurrence.valide_le = datetime.now(UTC)
    session.add(occurrence)
    session.commit()
    classe = session.get(Classe, occurrence.classe_id)
    _mettre_a_jour_suivi(session, classe, occurrence, seance, activite)


def marquer_annulee(session: Session, occurrence: OccurrenceSeance, motif: str, precision: str = "") -> None:
    if motif not in MOTIFS:
        raise ErreurSaisie("Choisis le motif de l'annulation.", "motif")
    occurrence.statut, occurrence.motif = ANNULEE, motif
    occurrence.seance_id = occurrence.activite_id = None
    occurrence.avancement = ""
    occurrence.resume = _texte(precision)
    occurrence.valide_le = datetime.now(UTC)
    session.add(occurrence)
    session.commit()


def remettre_a_valider(session: Session, occurrence: OccurrenceSeance) -> None:
    """Annule le pointage. Le suivi du référentiel n'est pas modifié (on le corrige dans son écran)."""
    occurrence.statut = A_VALIDER
    occurrence.motif = occurrence.avancement = occurrence.resume = ""
    occurrence.seance_id = occurrence.activite_id = None
    occurrence.valide_le = None
    session.add(occurrence)
    session.commit()


def libelle_etat(occurrence: OccurrenceSeance) -> str:
    if occurrence.statut == ANNULEE:
        return f"Annulée · {MOTIFS.get(occurrence.motif, 'Autre')}"
    if occurrence.statut == FAITE:
        return "Faite en partie" if occurrence.avancement == PARTIE else "Faite"
    return "À valider"


# --- Événements hors emploi du temps ------------------------------------------------


def lire_duree(texte: str) -> int:
    """« 1h30 », « 1 h 30 », « 2h », « 90 min », « 1,5 » (heures) → minutes.

    Un nombre entier seul compte en heures jusqu'à 12, en minutes au-delà (« 90 »).
    """
    brut = (texte or "").strip().lower().replace(" ", "").replace(",", ".")
    erreur = ErreurSaisie("Indique une durée, par exemple 1h30, 2h ou 45 min.", "duree")
    if not brut:
        raise erreur
    trouve = re.fullmatch(r"(\d+(?:\.\d+)?)h(\d{1,2})?(?:min)?", brut)
    if trouve:
        minutes = round(float(trouve[1]) * 60) + int(trouve[2] or 0)
    elif trouve := re.fullmatch(r"(\d+)(?:min|mn|m)", brut):
        minutes = int(trouve[1])
    elif re.fullmatch(r"\d+\.\d+", brut):
        minutes = round(float(brut) * 60)
    elif brut.isdigit():
        minutes = int(brut) * 60 if int(brut) <= 12 else int(brut)
    else:
        raise erreur
    if not 0 < minutes <= 24 * 60:
        raise erreur
    return minutes


def lire_pour(etablissement: Etablissement, valeur: str) -> tuple[int | None, int | None]:
    """« c:<classe> », « g:<groupe> », ou vide (pas de classe précise)."""
    genre, _, identifiant = (valeur or "").partition(":")
    for classe in etablissement.classes:
        if genre == "c" and str(classe.id) == identifiant:
            return classe.id, None
        for groupe in classe.groupes:
            if genre == "g" and str(groupe.id) == identifiant:
                return classe.id, groupe.id
    return None, None


def ajouter_evenement(
    session: Session,
    etablissement: Etablissement,
    *,
    type_: str,
    jour: str,
    duree: str,
    compte: bool,
    note: str = "",
    pour: str = "",
) -> EvenementHorsEDT:
    if type_ not in TYPES_EVENEMENT:
        type_ = "autre"
    try:
        date_evenement = date.fromisoformat((jour or "").strip())
    except ValueError as erreur:
        raise ErreurSaisie("Indique la date de l'événement.", "date") from erreur
    classe_id, groupe_id = lire_pour(etablissement, pour)
    evenement = EvenementHorsEDT(
        etablissement_id=etablissement.id, classe_id=classe_id, groupe_id=groupe_id, type=type_,
        date_evenement=date_evenement, duree_min=lire_duree(duree), compte_dans_heures=compte, note=_texte(note),
    )  # fmt: skip
    session.add(evenement)
    session.commit()
    session.refresh(evenement)
    return evenement


def evenements(
    session: Session, etablissement: Etablissement, debut: date | None = None, fin: date | None = None, pour: str = TOUS
) -> list[EvenementHorsEDT]:
    requete = select(EvenementHorsEDT).where(EvenementHorsEDT.etablissement_id == etablissement.id)
    if debut:
        requete = requete.where(EvenementHorsEDT.date_evenement >= debut)
    if fin:
        requete = requete.where(EvenementHorsEDT.date_evenement <= fin)
    garde = filtre_pour(etablissement, pour)
    liste = [e for e in session.exec(requete) if garde(e.classe_id, e.groupe_id)]
    return sorted(liste, key=lambda e: (e.date_evenement, e.id or 0))


def libelle_evenement(evenement: EvenementHorsEDT) -> str:
    return TYPES_EVENEMENT.get(evenement.type, TYPES_EVENEMENT["autre"])[0]


# --- Heures faites ------------------------------------------------------------------


@dataclass
class Heures:
    """Heures faites (en minutes) sur une période."""

    faites: int = 0  # séances de l'emploi du temps faites
    hors_edt: int = 0  # événements hors emploi du temps comptés dans mes heures
    annulees: int = 0
    nb_faites: int = 0
    nb_annulees: int = 0
    nb_a_valider: int = 0
    par_cle: dict[str, int] = field(default_factory=dict)  # « groupe:<id> », « classe:<id> », « ap », « autre »

    @property
    def total(self) -> int:
        return self.faites + self.hors_edt


def cle_occurrence(occurrence: OccurrenceSeance) -> str:
    """Même découpage que les heures prévues : AP à part, puis groupe, puis classe entière."""
    return cal.cle_creneau(occurrence)  # même attributs : type, groupe_id, classe_id


def cle_evenement(evenement: EvenementHorsEDT) -> str:
    if evenement.groupe_id:
        return f"groupe:{evenement.groupe_id}"
    if evenement.classe_id:
        return f"classe:{evenement.classe_id}"
    return "autre"


def compter_heures(liste: Iterable[OccurrenceSeance], evenements_: Iterable[EvenementHorsEDT] = ()) -> Heures:
    heures = Heures()
    for occurrence in liste:
        if occurrence.statut == FAITE:
            minutes = duree(occurrence)
            heures.faites += minutes
            heures.nb_faites += 1
            heures.par_cle[cle_occurrence(occurrence)] = heures.par_cle.get(cle_occurrence(occurrence), 0) + minutes
        elif occurrence.statut == ANNULEE:
            heures.annulees += duree(occurrence)
            heures.nb_annulees += 1
        else:
            heures.nb_a_valider += 1
    for evenement in evenements_:
        if evenement.compte_dans_heures:
            heures.hors_edt += evenement.duree_min
            cle = cle_evenement(evenement)
            heures.par_cle[cle] = heures.par_cle.get(cle, 0) + evenement.duree_min
    return heures


def heures_etablissement(session: Session, etablissement: Etablissement, debut: date | None = None, fin: date | None = None, pour: str = TOUS) -> Heures:
    return compter_heures(occurrences(session, etablissement, None, debut, fin, pour), evenements(session, etablissement, debut, fin, pour))


# --- Mois ---------------------------------------------------------------------------


def bornes_mois(mois: str) -> tuple[date, date]:
    """« 2027-01 » → (1er janvier, 31 janvier)."""
    try:
        annee_, numero = (int(x) for x in mois.split("-"))
        debut = date(annee_, numero, 1)
    except (ValueError, AttributeError) as erreur:
        raise ErreurSaisie("Choisis un mois.", "mois") from erreur
    suivant = date(annee_ + numero // 12, numero % 12 + 1, 1)
    return debut, date.fromordinal(suivant.toordinal() - 1)


def nom_mois(mois: str) -> str:
    debut, _ = bornes_mois(mois)
    return f"{format_fr.MOIS[debut.month - 1]} {debut.year}"


def mois_disponibles(session: Session, etablissement: Etablissement, aujourd_hui: date | None = None) -> list[str]:
    """Les mois qui ont des séances ou des événements, du plus récent au plus ancien."""
    jours = {o.date_seance for o in occurrences_des_classes(session, etablissement.classes)}
    jours |= {e.date_evenement for e in evenements(session, etablissement)}
    jours.add(aujourd_hui or date.today())
    return sorted({f"{j.year}-{j.month:02d}" for j in jours}, reverse=True)


def mois_de(jour: date) -> str:
    return f"{jour.year}-{jour.month:02d}"


def heure_texte(moment: time) -> str:
    return cal.ecrire_heure(moment)
