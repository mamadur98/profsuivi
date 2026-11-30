"""Suivi de la progression dans le référentiel, par activité et par groupe.

Une classe avec groupes est suivie groupe par groupe ; la vue « classe entière »
en est déduite : une activité n'y est faite que si elle l'est dans tous les groupes.
Une classe sans groupe est suivie directement (groupe_id vide).
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlmodel import Session, select

from ..modeles import Activite, Classe, Groupe, Referentiel, SuiviActivite

A_FAIRE = "a_faire"
EN_COURS = "en_cours"
FAIT_MOI = "fait_moi"
FAIT_TITULAIRE = "fait_titulaire"
STATUTS = (A_FAIRE, EN_COURS, FAIT_MOI, FAIT_TITULAIRE)
LIBELLES = {
    A_FAIRE: "À faire",
    EN_COURS: "En cours",
    FAIT_MOI: "Fait (moi)",
    FAIT_TITULAIRE: "Fait (titulaire)",
}
# Un clic fait passer au statut suivant. L'ordre suit le déroulé habituel :
# à faire → en cours → fait (moi). « Fait (titulaire) » sert surtout au début du remplacement.
SUIVANT = {A_FAIRE: EN_COURS, EN_COURS: FAIT_MOI, FAIT_MOI: FAIT_TITULAIRE, FAIT_TITULAIRE: A_FAIRE}
FAITS = (FAIT_MOI, FAIT_TITULAIRE)
SOURCES = ("manuel", "analyse_ia", "cahier_textes")

VUE_CLASSE = "classe"  # la classe entière (déduite des groupes, s'il y en a)


@dataclass(frozen=True)
class Etat:
    statut: str
    evaluee: bool

    @property
    def libelle(self) -> str:
        return LIBELLES[self.statut]


@dataclass(frozen=True)
class Compteurs:
    total: int
    fait_titulaire: int
    fait_moi: int
    en_cours: int
    a_faire: int
    evaluees: int

    @property
    def faites(self) -> int:
        return self.fait_titulaire + self.fait_moi

    def _pourcentage(self, nombre: int) -> float:
        return 100 * nombre / self.total if self.total else 0.0

    @property
    def pct_titulaire(self) -> float:
        return self._pourcentage(self.fait_titulaire)

    @property
    def pct_moi(self) -> float:
        return self._pourcentage(self.fait_moi)

    @property
    def pct_fait(self) -> float:
        return self._pourcentage(self.faites)


def etat_classe_entiere(etats: list[Etat]) -> Etat:
    """Combine les états des groupes : faite seulement si elle l'est dans tous les groupes."""
    if not etats:
        return Etat(A_FAIRE, False)
    statuts = [e.statut for e in etats]
    if all(s in FAITS for s in statuts):
        statut = FAIT_TITULAIRE if all(s == FAIT_TITULAIRE for s in statuts) else FAIT_MOI
    elif any(s != A_FAIRE for s in statuts):
        statut = EN_COURS
    else:
        statut = A_FAIRE
    return Etat(statut, all(e.evaluee for e in etats))


def compter(etats: Iterable[Etat]) -> Compteurs:
    etats = list(etats)
    return Compteurs(
        total=len(etats),
        fait_titulaire=sum(e.statut == FAIT_TITULAIRE for e in etats),
        fait_moi=sum(e.statut == FAIT_MOI for e in etats),
        en_cours=sum(e.statut == EN_COURS for e in etats),
        a_faire=sum(e.statut == A_FAIRE for e in etats),
        evaluees=sum(e.evaluee for e in etats),
    )


# --- Lecture ------------------------------------------------------------------------


def activites(referentiel: Referentiel, code_bloc: str | None = None) -> list[Activite]:
    return [a for b in referentiel.blocs if code_bloc in (None, b.code) for a in b.activites]


def _lignes(session: Session, classe: Classe) -> dict[tuple[int, int | None], SuiviActivite]:
    lignes = session.exec(select(SuiviActivite).where(SuiviActivite.classe_id == classe.id))
    return {(ligne.activite_id, ligne.groupe_id): ligne for ligne in lignes}


def _etat(ligne: SuiviActivite | None) -> Etat:
    return Etat(ligne.statut, ligne.evaluee) if ligne else Etat(A_FAIRE, False)


def etats(session: Session, classe: Classe, vue: str | int, liste: list[Activite]) -> dict[int, Etat]:
    """L'état de chaque activité pour la vue demandée : un groupe (id) ou VUE_CLASSE."""
    lignes = _lignes(session, classe)
    resultat = {}
    for activite in liste:
        if vue == VUE_CLASSE and classe.groupes:
            resultat[activite.id] = etat_classe_entiere(
                [_etat(lignes.get((activite.id, g.id))) for g in classe.groupes]
            )
        else:
            groupe_id = None if vue == VUE_CLASSE else vue
            resultat[activite.id] = _etat(lignes.get((activite.id, groupe_id)))
    return resultat


def groupe_de_la_vue(classe: Classe, vue: str) -> Groupe | None | str:
    """Interprète le paramètre de vue : VUE_CLASSE, ou l'id d'un groupe de la classe."""
    if vue == VUE_CLASSE or not classe.groupes:
        return VUE_CLASSE
    for groupe in classe.groupes:
        if str(groupe.id) == str(vue):
            return groupe
    return VUE_CLASSE


# --- Écriture -----------------------------------------------------------------------


def _cibles(classe: Classe, vue: str | int) -> list[int | None]:
    """Les groupes touchés par une modification : en vue classe entière, tous les groupes."""
    if vue == VUE_CLASSE:
        return [g.id for g in classe.groupes] or [None]
    return [int(vue)]


def _ligne(session: Session, classe: Classe, activite: Activite, groupe_id: int | None) -> SuiviActivite:
    ligne = session.exec(
        select(SuiviActivite).where(
            SuiviActivite.classe_id == classe.id,
            SuiviActivite.activite_id == activite.id,
            SuiviActivite.groupe_id == groupe_id if groupe_id is not None else SuiviActivite.groupe_id.is_(None),
        )
    ).first()
    return ligne or SuiviActivite(classe_id=classe.id, activite_id=activite.id, groupe_id=groupe_id)


def definir(
    session: Session,
    classe: Classe,
    activite: Activite,
    vue: str | int,
    statut: str | None = None,
    evaluee: bool | None = None,
    source: str = "manuel",
) -> None:
    if statut is not None and statut not in STATUTS:
        raise ValueError(f"Statut inconnu : {statut}")
    for groupe_id in _cibles(classe, vue):
        ligne = _ligne(session, classe, activite, groupe_id)
        if statut is not None:
            ligne.statut = statut
        if evaluee is not None:
            ligne.evaluee = evaluee
        ligne.source = source
        ligne.maj_le = datetime.now(UTC)
        session.add(ligne)
    session.commit()


def faire_avancer(session: Session, classe: Classe, activite: Activite, vue: str | int) -> Etat:
    """Passe l'activité au statut suivant (un clic sur le statut)."""
    actuel = etats(session, classe, vue, [activite])[activite.id]
    definir(session, classe, activite, vue, statut=SUIVANT[actuel.statut])
    return etats(session, classe, vue, [activite])[activite.id]


def basculer_evaluation(session: Session, classe: Classe, activite: Activite, vue: str | int) -> Etat:
    actuel = etats(session, classe, vue, [activite])[activite.id]
    definir(session, classe, activite, vue, evaluee=not actuel.evaluee)
    return etats(session, classe, vue, [activite])[activite.id]
