"""Calendrier : jours fériés, vacances, alternance A/B, heures prévues.

Règles (cahier des charges, §6) :
- durée d'un créneau = fin − début ;
- heures prévues = somme des créneaux de chaque semaine (A ou B selon l'alternance), du début
  à la fin du remplacement, sans les vacances, les jours fériés et les périodes (PFMP…) qui
  concernent le groupe du créneau ;
- l'alternance A/B saute les semaines de vacances.
"""

import json
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlmodel import Session, select

from ..modeles import AnneeScolaire, Classe, Creneau, Etablissement, JourSansCours, Periode
from .erreurs import ErreurSaisie
from . import reseau

JOURS = ("Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi")
SEMAINES = {"AB": "Toutes les semaines", "A": "Semaine A", "B": "Semaine B"}
TYPES_CRENEAU = {"cours": "Cours", "projet": "Projet", "ap": "AP / PP"}
TYPES_PERIODE = {"pfmp": "PFMP", "examen_blanc": "Examen blanc", "epreuves": "Épreuves du bac", "autre": "Autre"}
ZONES = ("A", "B", "C")
PARIS = ZoneInfo("Europe/Paris")
URL_CALENDRIER = "https://data.education.gouv.fr/api/explore/v2.1/catalog/datasets/fr-en-calendrier-scolaire/records"


# --- Heures et durées ---------------------------------------------------------------


def lire_heure(texte: str) -> time:
    """« 8h00 », « 8h », « 08:00 », « 8:15 » → time."""
    morceaux = (texte or "").strip().lower().replace("h", ":").rstrip(":").split(":")
    try:
        heures = int(morceaux[0])
        minutes = int(morceaux[1]) if len(morceaux) > 1 and morceaux[1] else 0
        return time(heures, minutes)
    except (ValueError, IndexError) as erreur:
        raise ErreurSaisie(f"« {texte} » n'est pas une heure (exemple : 8h00 ou 13:10).", "heure") from erreur


def ecrire_heure(moment: time) -> str:
    return f"{moment.hour}h{moment.minute:02d}"


def duree_min(creneau: Creneau) -> int:
    return (creneau.heure_fin.hour * 60 + creneau.heure_fin.minute) - (creneau.heure_debut.hour * 60 + creneau.heure_debut.minute)


# --- Jours fériés -------------------------------------------------------------------


def paques(annee: int) -> date:
    """Dimanche de Pâques (algorithme de Meeus/Jones/Butcher)."""
    a, b, c = annee % 19, annee // 100, annee % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mois = (h + l - 7 * m + 114) // 31
    jour = (h + l - 7 * m + 114) % 31 + 1
    return date(annee, mois, jour)


def jours_feries(annee: int) -> dict[date, str]:
    """Jours fériés nationaux (France métropolitaine)."""
    p = paques(annee)
    return {
        date(annee, 1, 1): "Jour de l'an",
        p + timedelta(days=1): "Lundi de Pâques",
        date(annee, 5, 1): "Fête du travail",
        date(annee, 5, 8): "Victoire 1945",
        p + timedelta(days=39): "Ascension",
        p + timedelta(days=50): "Lundi de Pentecôte",
        date(annee, 7, 14): "Fête nationale",
        date(annee, 8, 15): "Assomption",
        date(annee, 11, 1): "Toussaint",
        date(annee, 11, 11): "Armistice 1918",
        date(annee, 12, 25): "Noël",
    }


def bornes_annee(libelle: str) -> tuple[int, int]:
    premiere, seconde = libelle.split("-")
    return int(premiere), int(seconde)


def feries_annee_scolaire(libelle: str) -> dict[date, str]:
    premiere, seconde = bornes_annee(libelle)
    debut, fin = date(premiere, 9, 1), date(seconde, 7, 31)
    feries = {**jours_feries(premiere), **jours_feries(seconde)}
    return {jour: nom for jour, nom in sorted(feries.items()) if debut <= jour <= fin and jour.weekday() < 5}


# --- Jours sans cours et alternance -------------------------------------------------


def jours_de(debut: date, fin: date) -> Iterable[date]:
    jour = debut
    while jour <= fin:
        yield jour
        jour += timedelta(days=1)


def jours_off(sans_cours: Iterable[JourSansCours], feries: Iterable[date]) -> set[date]:
    off = set(feries)
    for periode in sans_cours:
        off.update(jours_de(periode.date_debut, periode.date_fin))
    return off


def lundi(jour: date) -> date:
    return jour - timedelta(days=jour.weekday())


def _semaine_de_vacances(lundi_semaine: date, off: set[date]) -> bool:
    return all(lundi_semaine + timedelta(days=i) in off for i in range(5))


def type_semaine(jour: date, premiere_semaine_a: date, off: set[date]) -> str:
    """« A » ou « B » : la semaine de premiere_semaine_a est A, puis on alterne chaque
    semaine de cours ; les semaines entièrement en vacances ne comptent pas."""
    origine, cible = lundi(premiere_semaine_a), lundi(jour)
    pas = timedelta(days=7) if cible >= origine else timedelta(days=-7)
    rang, courant = 0, origine
    while courant != cible:
        courant += pas
        if not _semaine_de_vacances(courant, off):
            rang += 1
    return "A" if rang % 2 == 0 else "B"


# --- Heures prévues -----------------------------------------------------------------


@dataclass
class Bilan:
    """Heures prévues sur une période, en minutes."""

    brut: int = 0  # emploi du temps sur la période, avant déductions
    vacances: int = 0  # retiré : vacances, jours fériés, jours sans cours
    periodes: int = 0  # retiré : PFMP, examens…
    prevu: int = 0
    par_cle: dict[str, int] = field(default_factory=dict)  # « groupe:<id> », « classe:<id> », « ap »
    par_periode: dict[int, int] = field(default_factory=dict)  # minutes retirées par chaque période


def cle_creneau(creneau: Creneau) -> str:
    if creneau.type == "ap":
        return "ap"
    return f"groupe:{creneau.groupe_id}" if creneau.groupe_id else f"classe:{creneau.classe_id}"


def periode_concerne(periode: Periode, creneau: Creneau) -> bool:
    """Une période de la classe entière concerne tous ses créneaux ; celle d'un groupe, les créneaux de ce groupe."""
    if periode.classe_id != creneau.classe_id:
        return False
    return periode.groupe_id is None or periode.groupe_id == creneau.groupe_id


def creneaux_du_jour(creneaux: list[Creneau], jour: date, semaine: str | None) -> list[Creneau]:
    return [
        c for c in creneaux
        if c.jour == jour.weekday() and (semaine is None or c.semaine in ("AB", semaine))
    ]  # fmt: skip


@dataclass(frozen=True)
class Passage:
    """Un créneau de l'emploi du temps à une date : il a lieu, sauf jour off ou période qui le concerne."""

    jour: date
    creneau: Creneau
    off: bool = False  # vacances, jour férié, jour sans cours
    periode: Periode | None = None  # PFMP, examen… qui concerne ce créneau

    @property
    def a_lieu(self) -> bool:
        return not self.off and self.periode is None


def parcourir(
    creneaux: list[Creneau],
    debut: date,
    fin: date,
    off: set[date],
    periodes: list[Periode],
    premiere_semaine_a: date | None,
) -> Iterable[Passage]:
    """Chaque créneau de chaque jour de classe entre deux dates (incluses), dans l'ordre.

    premiere_semaine_a vide : pas d'alternance, tous les créneaux ont lieu chaque semaine.
    """
    semaines: dict[date, str] = {}
    for jour in jours_de(debut, fin):
        if jour.weekday() > 4:
            continue
        semaine = None
        if premiere_semaine_a:
            semaine = semaines.get(lundi(jour)) or semaines.setdefault(lundi(jour), type_semaine(jour, premiere_semaine_a, off))
        for creneau in sorted(creneaux_du_jour(creneaux, jour, semaine), key=lambda c: c.heure_debut):
            if jour in off:
                yield Passage(jour, creneau, off=True)
                continue
            retire = next((p for p in periodes if p.date_debut <= jour <= p.date_fin and periode_concerne(p, creneau)), None)
            yield Passage(jour, creneau, periode=retire)


def calculer(
    creneaux: list[Creneau],
    debut: date,
    fin: date,
    off: set[date],
    periodes: list[Periode],
    premiere_semaine_a: date | None,
) -> Bilan:
    """premiere_semaine_a vide : pas d'alternance, tous les créneaux ont lieu chaque semaine."""
    bilan = Bilan()
    for passage in parcourir(creneaux, debut, fin, off, periodes, premiere_semaine_a):
        minutes = duree_min(passage.creneau)
        bilan.brut += minutes
        if passage.off:
            bilan.vacances += minutes
        elif passage.periode is not None:
            bilan.periodes += minutes
            bilan.par_periode[passage.periode.id] = bilan.par_periode.get(passage.periode.id, 0) + minutes
        else:
            bilan.prevu += minutes
            cle = cle_creneau(passage.creneau)
            bilan.par_cle[cle] = bilan.par_cle.get(cle, 0) + minutes
    return bilan


def totaux_semaine(creneaux: list[Creneau], semaine: str | None) -> dict[str, int]:
    """Minutes d'une semaine type (A, B, ou toutes si pas d'alternance), par clé et au total."""
    totaux: dict[str, int] = {"total": 0}
    for creneau in creneaux:
        if semaine is not None and creneau.semaine not in ("AB", semaine):
            continue
        minutes = duree_min(creneau)
        totaux["total"] += minutes
        totaux[cle_creneau(creneau)] = totaux.get(cle_creneau(creneau), 0) + minutes
    return totaux


# --- Accès aux données --------------------------------------------------------------


def classes_etablissement(etablissement: Etablissement) -> list[Classe]:
    return list(etablissement.classes)


def creneaux_etablissement(session: Session, etablissement: Etablissement) -> list[Creneau]:
    ids = [c.id for c in etablissement.classes]
    if not ids:
        return []
    return list(session.exec(select(Creneau).where(Creneau.classe_id.in_(ids)).order_by(Creneau.jour, Creneau.heure_debut)))


def periodes_etablissement(session: Session, etablissement: Etablissement) -> list[Periode]:
    ids = [c.id for c in etablissement.classes]
    if not ids:
        return []
    return list(session.exec(select(Periode).where(Periode.classe_id.in_(ids)).order_by(Periode.date_debut)))


def jours_sans_cours(session: Session, annee: AnneeScolaire) -> list[JourSansCours]:
    return list(session.exec(select(JourSansCours).where(JourSansCours.annee_id == annee.id).order_by(JourSansCours.date_debut)))


def ensemble_off(session: Session, annee: AnneeScolaire) -> set[date]:
    return jours_off(jours_sans_cours(session, annee), feries_annee_scolaire(annee.libelle))


def bornes_remplacement(session: Session, annee: AnneeScolaire, etablissement: Etablissement) -> tuple[date, date]:
    """Du début du remplacement (ou de la rentrée) à sa fin (ou à la fin de l'année scolaire)."""
    premiere, seconde = bornes_annee(annee.libelle)
    debut = etablissement.date_debut or date(premiere, 9, 1)
    fin_annee = fin_annee_scolaire(session, annee)
    fin = etablissement.date_fin if (etablissement.date_fin and not etablissement.fin_inconnue) else fin_annee
    return debut, fin


def fin_annee_scolaire(session: Session, annee: AnneeScolaire) -> date:
    """La veille des vacances d'été si elles sont connues, sinon le 4 juillet."""
    _, seconde = bornes_annee(annee.libelle)
    for periode in jours_sans_cours(session, annee):
        if periode.date_debut.month in (6, 7) and periode.date_debut.year == seconde and periode.date_fin.month >= 8:
            return periode.date_debut - timedelta(days=1)
    return date(seconde, 7, 4)


def bilan_etablissement(
    session: Session, annee: AnneeScolaire, etablissement: Etablissement, debut: date | None = None, fin: date | None = None
) -> Bilan:
    borne_debut, borne_fin = bornes_remplacement(session, annee, etablissement)
    return calculer(
        creneaux_etablissement(session, etablissement),
        max(debut, borne_debut) if debut else borne_debut,
        min(fin, borne_fin) if fin else borne_fin,
        ensemble_off(session, annee),
        periodes_etablissement(session, etablissement),
        etablissement.premiere_semaine_a if etablissement.alternance_ab else None,
    )


def semaine_courante(session: Session, annee: AnneeScolaire, etablissement: Etablissement, jour: date | None = None) -> str | None:
    if not (etablissement.alternance_ab and etablissement.premiere_semaine_a):
        return None
    return type_semaine(jour or date.today(), etablissement.premiere_semaine_a, ensemble_off(session, annee))


# --- Libellés et couleurs ---------------------------------------------------------


def choix_pour(etablissement: Etablissement) -> list[tuple[str, str]]:
    """Options « pour qui » : classe entière ou un groupe, pour chaque classe de l'établissement."""
    plusieurs = len(etablissement.classes) > 1
    options = []
    for classe in etablissement.classes:
        prefixe = f"{classe.nom} · " if plusieurs else ""
        options.append((f"c:{classe.id}", f"{prefixe}Classe entière"))
        options += [(f"g:{g.id}", f"{prefixe}{g.nom}") for g in classe.groupes]
    return options


def libelles_cles(etablissement: Etablissement) -> dict[str, str]:
    plusieurs = len(etablissement.classes) > 1
    libelles = {"ap": "AP / PP"}
    for classe in etablissement.classes:
        prefixe = f"{classe.nom} · " if plusieurs else ""
        libelles[f"classe:{classe.id}"] = f"{prefixe}Classe entière"
        for groupe in classe.groupes:
            libelles[f"groupe:{groupe.id}"] = f"{prefixe}{groupe.nom}"
    return libelles


def couleur_creneau(creneau: Creneau, classes: dict[int, Classe]) -> str:
    """Classe CSS de couleur : AP en violet, classe entière en orange, groupes en bleu puis vert."""
    if creneau.type == "ap":
        return "ap"
    if creneau.groupe_id is None:
        return "classe"
    groupes = [g.id for g in classes[creneau.classe_id].groupes]
    return f"groupe-{(groupes.index(creneau.groupe_id) % 2) + 1}" if creneau.groupe_id in groupes else "classe"


# --- Créneaux -----------------------------------------------------------------------


def _texte(valeur: str, maximum: int = 120) -> str:
    return " ".join((valeur or "").split())[:maximum]


def enregistrer_creneau(
    session: Session,
    creneau: Creneau,
    *,
    classe: Classe,
    groupe_id: int | None,
    jour: int,
    debut: str,
    fin: str,
    semaine: str,
    type_: str,
    intitule: str,
    salle: str,
) -> Creneau:
    if jour not in range(5):
        raise ErreurSaisie("Choisis un jour du lundi au vendredi.", "jour")
    heure_debut, heure_fin = lire_heure(debut), lire_heure(fin)
    if heure_fin <= heure_debut:
        raise ErreurSaisie("L'heure de fin doit être après l'heure de début.", "heure")
    if semaine not in SEMAINES:
        semaine = "AB"
    if type_ not in TYPES_CRENEAU:
        type_ = "cours"
    if groupe_id is not None and groupe_id not in {g.id for g in classe.groupes}:
        raise ErreurSaisie("Ce groupe n'appartient pas à la classe.", "pour")
    creneau.classe_id, creneau.groupe_id = classe.id, groupe_id
    creneau.jour, creneau.heure_debut, creneau.heure_fin = jour, heure_debut, heure_fin
    creneau.semaine, creneau.type = semaine, type_
    creneau.intitule, creneau.salle = _texte(intitule) or TYPES_CRENEAU[type_], _texte(salle, 40)
    session.add(creneau)
    session.commit()
    session.refresh(creneau)
    return creneau


def configurer_alternance(session: Session, etablissement: Etablissement, active: bool, premiere_semaine_a: str) -> None:
    jour = None
    if (premiere_semaine_a or "").strip():
        try:
            jour = date.fromisoformat(premiere_semaine_a.strip())
        except ValueError as erreur:
            raise ErreurSaisie("Cette date n'est pas valide.", "premiere_semaine_a") from erreur
    if active and jour is None:
        raise ErreurSaisie("Indique un jour de la première semaine A.", "premiere_semaine_a")
    etablissement.alternance_ab = active
    etablissement.premiere_semaine_a = lundi(jour) if jour else None
    session.add(etablissement)
    session.commit()


# --- Périodes et jours sans cours ---------------------------------------------------


def _dates(debut: str, fin: str) -> tuple[date, date]:
    try:
        date_debut = date.fromisoformat((debut or "").strip())
        date_fin = date.fromisoformat((fin or "").strip()) if (fin or "").strip() else date_debut
    except ValueError as erreur:
        raise ErreurSaisie("Indique des dates valides.", "dates") from erreur
    if date_fin < date_debut:
        raise ErreurSaisie("La date de fin doit être après la date de début.", "dates")
    return date_debut, date_fin


def ajouter_periode(session: Session, classe: Classe, groupe_id: int | None, type_: str, libelle: str, debut: str, fin: str) -> Periode:
    date_debut, date_fin = _dates(debut, fin)
    if groupe_id is not None and groupe_id not in {g.id for g in classe.groupes}:
        raise ErreurSaisie("Ce groupe n'appartient pas à la classe.", "pour")
    type_ = type_ if type_ in TYPES_PERIODE else "autre"
    periode = Periode(
        classe_id=classe.id, groupe_id=groupe_id, type=type_, libelle=_texte(libelle) or TYPES_PERIODE[type_],
        date_debut=date_debut, date_fin=date_fin,
    )  # fmt: skip
    session.add(periode)
    session.commit()
    session.refresh(periode)
    return periode


def ajouter_jour_sans_cours(session: Session, annee: AnneeScolaire, libelle: str, debut: str, fin: str, source: str = "manuel") -> JourSansCours:
    date_debut, date_fin = _dates(debut, fin)
    libelle = _texte(libelle)
    if not libelle:
        raise ErreurSaisie("Donne un nom à cette période (ex. : Vacances de Noël).", "libelle")
    ligne = JourSansCours(annee_id=annee.id, libelle=libelle, date_debut=date_debut, date_fin=date_fin, source=source)
    session.add(ligne)
    session.commit()
    return ligne


# --- Import du calendrier scolaire officiel -----------------------------------------


class ImportImpossible(ErreurSaisie):
    """Le calendrier officiel n'a pas pu être récupéré. Le message s'adresse à l'utilisateur."""


def _date_locale(texte: str) -> date:
    return datetime.fromisoformat(texte).astimezone(PARIS).date()


def interpreter_calendrier(enregistrements: list[dict]) -> list[tuple[str, date, date]]:
    """Transforme les données officielles en périodes sans cours (premier et dernier jour inclus).

    Dans ces données, la date de fin est le jour de la reprise (exclu), sauf pour un pont d'un
    jour (début = fin). Pour une même période, on garde les dates les plus fréquentes parmi
    les académies de la zone ; les dates propres aux enseignants sont ignorées.
    """
    candidats: dict[str, Counter] = {}
    for enregistrement in enregistrements:
        if enregistrement.get("population") == "Enseignants":
            continue
        try:
            debut = _date_locale(enregistrement["start_date"])
            fin = _date_locale(enregistrement["end_date"])
        except (KeyError, TypeError, ValueError):
            continue
        dernier = fin if fin == debut else fin - timedelta(days=1)
        if dernier < debut:
            continue
        description = " ".join(str(enregistrement.get("description", "Vacances")).split())
        candidats.setdefault(description, Counter())[(debut, dernier)] += 1
    resultat = [(description, *compteur.most_common(1)[0][0]) for description, compteur in candidats.items()]
    return sorted(resultat, key=lambda element: element[1])


def telecharger_calendrier(libelle_annee: str, zone: str) -> list[dict]:
    """Interroge data.education.gouv.fr (données publiques). Seules l'année et la zone sont envoyées."""
    if zone not in ZONES:
        raise ImportImpossible("Choisis d'abord ta zone de vacances (A, B ou C).")
    filtre = f'annee_scolaire="{libelle_annee}" and zones="Zone {zone}"'
    url = f"{URL_CALENDRIER}?{urllib.parse.urlencode({'where': filtre, 'limit': 100})}"
    requete = urllib.request.Request(url, headers={"User-Agent": "ProfSuivi"})
    try:
        with reseau.ouvrir(requete, timeout=15) as reponse:
            donnees = json.load(reponse)
    except (OSError, ValueError) as erreur:
        raise ImportImpossible(
            "Le calendrier officiel n'a pas pu être récupéré (pas de connexion Internet ?). "
            "Tu peux ajouter tes vacances à la main ci-dessous."
        ) from erreur
    enregistrements = donnees.get("results", []) if isinstance(donnees, dict) else []
    if not enregistrements:
        raise ImportImpossible(f"Le calendrier officiel ne contient pas encore l'année {libelle_annee} pour la zone {zone}.")
    return enregistrements


def importer_vacances(session: Session, annee: AnneeScolaire, zone: str, enregistrements: list[dict] | None = None) -> int:
    """Remplace les vacances importées de l'année par celles du calendrier officiel."""
    enregistrements = enregistrements if enregistrements is not None else telecharger_calendrier(annee.libelle, zone)
    periodes = interpreter_calendrier(enregistrements)
    if not periodes:
        raise ImportImpossible("Aucune période de vacances n'a été trouvée dans le calendrier officiel.")
    for ancienne in session.exec(select(JourSansCours).where(JourSansCours.annee_id == annee.id, JourSansCours.source == "officiel")):
        session.delete(ancienne)
    for libelle, debut, fin in periodes:
        session.add(JourSansCours(annee_id=annee.id, libelle=libelle, date_debut=debut, date_fin=fin, source="officiel"))
    annee.zone_vacances = zone
    session.add(annee)
    session.commit()
    return len(periodes)
