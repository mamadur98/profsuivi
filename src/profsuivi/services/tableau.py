"""Tableau de bord : jauges, barres par bloc, alertes et chiffres clés.

Règles (cahier des charges, §4.3 et §6) :
- jauge du référentiel = activités « fait (titulaire) » + « fait (moi) » / total ;
- jauge des heures = heures faites / heures prévues ;
- retard : heures restantes avant la fin du remplacement comparées aux activités restantes
  × la durée moyenne d'une activité (séances de la bibliothèque, ou 6 h par défaut) ;
- équilibre entre groupes : écart d'heures faites > 2 h, ou d'activités terminées > 1 ;
- séances à valider : séances passées pas encore pointées.
"""

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlmodel import Session, select

from .. import format_fr
from ..modeles import AnneeScolaire, Classe, Etablissement, OccurrenceSeance, Referentiel
from . import bibliotheque as biblio
from . import cahier
from . import calendrier as cal
from . import suivi

DUREE_ACTIVITE_DEFAUT = 6 * 60  # minutes
ECART_HEURES_MAX = 2 * 60
ECART_ACTIVITES_MAX = 1


# --- Vue choisie : classe entière ou groupe ------------------------------------------


@dataclass(frozen=True)
class Vue:
    """Ce que montre le tableau de bord : une classe entière, ou un de ses groupes."""

    classe: Classe
    groupe_id: int | None = None

    @property
    def code(self) -> str:
        return f"g:{self.groupe_id}" if self.groupe_id else f"c:{self.classe.id}"

    @property
    def vue_suivi(self) -> int | str:
        return self.groupe_id if self.groupe_id else suivi.VUE_CLASSE

    @property
    def etablissement(self) -> Etablissement:
        return self.classe.etablissement


def options_vues(classes: list[Classe]) -> list[tuple[str, str]]:
    """« 1re A · Lycée Exemple », puis « 1re A · Groupe G1 »…"""
    options = []
    for classe in classes:
        options.append((f"c:{classe.id}", f"{classe.nom} · {classe.etablissement.nom}"))
        options += [(f"g:{g.id}", f"{classe.nom} · Groupe {g.nom}") for g in classe.groupes]
    return options


def lire_vue(classes: list[Classe], code: str | None) -> Vue | None:
    genre, _, identifiant = (code or "").partition(":")
    for classe in classes:
        if genre == "c" and str(classe.id) == identifiant:
            return Vue(classe)
        for groupe in classe.groupes:
            if genre == "g" and str(groupe.id) == identifiant:
                return Vue(classe, groupe.id)
    return Vue(classes[0]) if classes else None


# --- Heures -------------------------------------------------------------------------


def creneaux_de_la_vue(session: Session, vue: Vue) -> list:
    """Les créneaux de la classe ; pour un groupe : les siens et ceux de la classe entière."""
    garde = cahier.filtre_pour(vue.etablissement, vue.code)
    return [c for c in cal.creneaux_etablissement(session, vue.etablissement) if garde(c.classe_id, c.groupe_id)]


def prevu(session: Session, annee: AnneeScolaire, vue: Vue, debut: date | None = None, fin: date | None = None) -> cal.Bilan:
    borne_debut, borne_fin = cal.bornes_remplacement(session, annee, vue.etablissement)
    etablissement = vue.etablissement
    return cal.calculer(
        creneaux_de_la_vue(session, vue),
        max(debut, borne_debut) if debut else borne_debut,
        min(fin, borne_fin) if fin else borne_fin,
        cal.ensemble_off(session, annee),
        cal.periodes_etablissement(session, etablissement),
        etablissement.premiere_semaine_a if etablissement.alternance_ab else None,
    )


def restant(session: Session, annee: AnneeScolaire, vue: Vue, aujourd_hui: date) -> int:
    """Minutes prévues à partir de demain jusqu'à la fin du remplacement."""
    return prevu(session, annee, vue, debut=aujourd_hui + timedelta(days=1)).prevu


# --- Alertes ------------------------------------------------------------------------


def duree_moyenne_activite(session: Session) -> int:
    """Durée moyenne des séances préparées par activité (bibliothèque), 6 h sans données."""
    durees = [d for d in biblio.duree_par_activite(session).values() if d > 0]
    return round(sum(durees) / len(durees)) if durees else DUREE_ACTIVITE_DEFAUT


@dataclass
class Retard:
    restant: int  # minutes restantes
    necessaire: int  # minutes nécessaires
    activites_restantes: int
    manquantes: int  # activités qui risquent de ne pas être faites
    blocs: list[str] = field(default_factory=list)  # blocs de ces activités
    nom: str = ""  # groupe concerné, si besoin

    @property
    def texte(self) -> str:
        pluriel = "s" if self.manquantes > 1 else ""
        debut = f"{self.nom} : " if self.nom else ""
        blocs = f" ({format_fr.liste(self.blocs)})" if self.blocs else ""
        return (
            f"{debut}il reste {format_fr.duree(self.restant) if self.restant else '0 h'} pour {self.activites_restantes} "
            f"activité{'s' if self.activites_restantes > 1 else ''}. À ce rythme, il manquera environ "
            f"{self.manquantes} activité{pluriel}{blocs}."
        )


def calculer_retard(restant_min: int, restantes: list[tuple[str, int]], duree_moyenne: int) -> Retard | None:
    """restantes : (code du bloc, durée en minutes) de chaque activité pas encore faite, dans l'ordre.

    Les heures restantes sont réparties sur les activités dans l'ordre du référentiel : celles
    qui ne rentrent plus risquent de ne pas être faites.
    """
    necessaire = sum(d for _, d in restantes)
    if not restantes or necessaire <= restant_min:
        return None
    disponible, manquantes, blocs = restant_min, 0, []
    for bloc, duree in restantes:
        if disponible >= duree:
            disponible -= duree
            continue
        disponible = 0
        manquantes += 1
        if bloc not in blocs:
            blocs.append(bloc)
    manquantes = max(1, min(manquantes, math.ceil((necessaire - restant_min) / max(duree_moyenne, 1))))
    return Retard(restant_min, necessaire, len(restantes), manquantes, blocs)


def activites_restantes(session: Session, classe: Classe, vue: int | str, duree_moyenne: int) -> list[tuple[str, int]]:
    referentiel = session.get(Referentiel, classe.referentiel_id) if classe.referentiel_id else None
    if referentiel is None:
        return []
    restantes = []
    for bloc in referentiel.blocs:
        etats = suivi.etats(session, classe, vue, list(bloc.activites))
        restantes += [(bloc.code, duree_moyenne) for a in bloc.activites if etats[a.id].statut not in suivi.FAITS]
    return restantes


@dataclass
class Equilibre:
    en_retard: str  # nom du groupe en retard
    en_avance: str
    ecart_heures: int  # minutes
    ecart_activites: int
    cause: str = ""

    @property
    def texte(self) -> str:
        morceaux = []
        if self.ecart_heures > ECART_HEURES_MAX:
            morceaux.append(f"{format_fr.duree(self.ecart_heures)} de moins")
        if self.ecart_activites > ECART_ACTIVITES_MAX:
            morceaux.append(f"{self.ecart_activites} activités terminées de moins")
        cause = f" ({self.cause})" if self.cause else ""
        return f"Le groupe {self.en_retard} a {' et '.join(morceaux)} que {self.en_avance}{cause}."


def calculer_equilibre(groupes: list[tuple[str, int, int]]) -> Equilibre | None:
    """groupes : (nom, minutes faites, activités terminées). Compare le plus avancé au moins avancé."""
    if len(groupes) < 2:
        return None
    par_heures = sorted(groupes, key=lambda g: (g[1], g[2]))
    retard, avance = par_heures[0], par_heures[-1]
    ecart_heures = avance[1] - retard[1]
    par_activites = sorted(groupes, key=lambda g: g[2])
    ecart_activites = par_activites[-1][2] - par_activites[0][2]
    if ecart_heures > ECART_HEURES_MAX:
        return Equilibre(retard[0], avance[0], ecart_heures, ecart_activites if ecart_activites > ECART_ACTIVITES_MAX else 0)
    if ecart_activites > ECART_ACTIVITES_MAX:
        return Equilibre(par_activites[0][0], par_activites[-1][0], 0, ecart_activites)
    return None


def derniere_annulation(session: Session, classe: Classe, groupe_id: int) -> str:
    """« séance annulée le 7 janvier, grève » : la cause probable d'un retard."""
    annulees = session.exec(
        select(OccurrenceSeance).where(
            OccurrenceSeance.classe_id == classe.id, OccurrenceSeance.groupe_id == groupe_id, OccurrenceSeance.statut == cahier.ANNULEE
        )
    ).all()
    if not annulees:
        return ""
    derniere = max(annulees, key=lambda o: (o.date_seance, o.heure_debut))
    jour = format_fr.jour(derniere.date_seance).rsplit(" ", 1)[0]
    return f"séance annulée le {jour}, {cahier.MOTIFS.get(derniere.motif, 'autre').lower()}"


# --- Synthèse -----------------------------------------------------------------------


@dataclass
class BarreBloc:
    code: str
    intitule: str
    compteurs: suivi.Compteurs


@dataclass
class Tableau:
    vue: Vue
    referentiel: Referentiel | None
    compteurs: suivi.Compteurs | None
    blocs: list[BarreBloc]
    heures: cahier.Heures
    prevu: int
    restant: int
    par_activite_restante: int | None
    detail_heures: list[tuple[str, int]]
    retards: list[Retard]
    equilibre: Equilibre | None
    a_valider: int
    annulees: int
    dernieres: list[tuple[OccurrenceSeance, str]]
    controles: int = 0

    @property
    def pct_heures(self) -> float:
        return min(100.0, 100 * self.heures.total / self.prevu) if self.prevu else 0.0


def compter_controles(session: Session, classe: Classe) -> int:
    """Contrôles et sujets type examen générés avec le générateur."""
    from .generateur import compter_controles as compter

    return compter(session)


def construire(session: Session, annee: AnneeScolaire, vue: Vue, aujourd_hui: date | None = None) -> Tableau:
    aujourd_hui = aujourd_hui or date.today()
    classe, etablissement = vue.classe, vue.etablissement
    referentiel = session.get(Referentiel, classe.referentiel_id) if classe.referentiel_id else None
    compteurs, blocs = None, []
    if referentiel is not None:
        toutes = suivi.activites(referentiel)
        etats = suivi.etats(session, classe, vue.vue_suivi, toutes)
        compteurs = suivi.compter(etats.values())
        blocs = [BarreBloc(b.code, b.intitule, suivi.compter(etats[a.id] for a in b.activites)) for b in referentiel.blocs]

    heures = cahier.heures_etablissement(session, etablissement, pour=vue.code)
    bilan = prevu(session, annee, vue)
    reste = restant(session, annee, vue, aujourd_hui)
    duree_moyenne = duree_moyenne_activite(session)

    # Retard : par groupe (une classe à groupes avance groupe par groupe), ou pour la classe sans groupe.
    retards = []
    cibles = [vue.groupe_id] if vue.groupe_id else ([g.id for g in classe.groupes] or [None])
    noms = {g.id: g.nom for g in classe.groupes}
    for groupe_id in cibles:
        vue_cible = Vue(classe, groupe_id)
        restantes = activites_restantes(session, classe, vue_cible.vue_suivi, duree_moyenne)
        retard = calculer_retard(restant(session, annee, vue_cible, aujourd_hui), restantes, duree_moyenne)
        if retard:
            retard.nom = noms.get(groupe_id, "") if len(cibles) > 1 else ""
            retards.append(retard)

    equilibre = None
    if not vue.groupe_id and len(classe.groupes) >= 2 and referentiel is not None:
        stats = []
        for groupe in classe.groupes:
            faites = cahier.heures_etablissement(session, etablissement, pour=f"g:{groupe.id}").total
            terminees = suivi.compter(suivi.etats(session, classe, groupe.id, suivi.activites(referentiel)).values()).fait_moi
            stats.append((groupe.nom, faites, terminees))
        equilibre = calculer_equilibre(stats)
        if equilibre:
            groupe = next(g for g in classe.groupes if g.nom == equilibre.en_retard)
            equilibre.cause = derniere_annulation(session, classe, groupe.id)

    nb_restantes = (compteurs.total - compteurs.faites) if compteurs else 0
    occurrences = cahier.occurrences(session, etablissement, pour=vue.code)
    faites = [o for o in occurrences if o.statut == cahier.FAITE]
    libelles = {**cal.libelles_cles(etablissement), "autre": "Sans classe précise"}
    return Tableau(
        vue=vue,
        referentiel=referentiel,
        compteurs=compteurs,
        blocs=blocs,
        heures=heures,
        prevu=bilan.prevu,
        restant=reste,
        par_activite_restante=round(reste / nb_restantes) if nb_restantes else None,
        detail_heures=[(libelles.get(cle, cle), minutes) for cle, minutes in sorted(heures.par_cle.items(), key=lambda e: list(libelles).index(e[0]) if e[0] in libelles else 99)],
        retards=retards,
        equilibre=equilibre,
        a_valider=sum(o.statut == cahier.A_VALIDER for o in occurrences if o.classe_id == classe.id),
        annulees=sum(o.statut == cahier.ANNULEE for o in occurrences),
        dernieres=[(o, cahier.ce_qui_a_ete_fait(session, o)) for o in reversed(faites[-3:])],
        controles=compter_controles(session, classe),
    )
