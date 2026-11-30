"""Établissements, classes, groupes et contacts de l'année active."""

import re
from dataclasses import dataclass
from datetime import date

from sqlmodel import Session, select

from .. import format_fr
from ..modeles import AnneeScolaire, Classe, Contact, Etablissement, Groupe
from .erreurs import ErreurSaisie

LONGUEUR_MAX_NOM = 120
LONGUEUR_MAX_GROUPE = 40
NOMBRE_MAX_GROUPES = 10
LONGUEUR_MAX_TEXTE = 20_000

# (code, libellé, aide) : les rôles proposés dans « Contacts utiles ».
ROLES_CONTACT = (
    ("titulaire", "Prof titulaire", "Nom, mail"),
    ("ddfpt", "DDFPT (chef de travaux)", "Nom, mail"),
    ("professeur_principal", "Professeur principal", "Nom, mail"),
    ("vie_scolaire", "Vie scolaire / CPE", "Nom, téléphone"),
)
CODES_ROLES = tuple(code for code, _, _ in ROLES_CONTACT)


# --- Statut et période --------------------------------------------------------------


@dataclass(frozen=True)
class Statut:
    code: str
    libelle: str
    rang: int  # ordre d'affichage


EN_COURS = Statut("en-cours", "En cours", 0)
A_VENIR = Statut("a-venir", "À venir", 1)
TERMINE = Statut("termine", "Terminé", 2)


def statut(etablissement: Etablissement, aujourd_hui: date | None = None) -> Statut:
    """Déduit de la période : à venir avant le début, terminé après la fin, sinon en cours."""
    jour = aujourd_hui or date.today()
    if etablissement.date_debut and jour < etablissement.date_debut:
        return A_VENIR
    if etablissement.date_fin and not etablissement.fin_inconnue and jour > etablissement.date_fin:
        return TERMINE
    return EN_COURS


def texte_periode(etablissement: Etablissement, aujourd_hui: date | None = None) -> str:
    jour = aujourd_hui or date.today()
    debut = etablissement.date_debut
    fin = None if etablissement.fin_inconnue else etablissement.date_fin
    if debut and fin:
        return f"Du {format_fr.jour(debut)} au {format_fr.jour(fin)}"
    if debut:
        suite = " (fin pas encore connue)" if etablissement.fin_inconnue else ""
        mot = "À partir du" if jour < debut else "Depuis le"
        return f"{mot} {format_fr.jour(debut)}{suite}"
    if fin:
        return f"Jusqu'au {format_fr.jour(fin)}"
    return "Période à préciser"


# --- Saisie -------------------------------------------------------------------------


def _nom(valeur: str, message_vide: str, champ: str = "nom", maximum: int = LONGUEUR_MAX_NOM) -> str:
    valeur = " ".join((valeur or "").split())
    if not valeur:
        raise ErreurSaisie(message_vide, champ)
    if len(valeur) > maximum:
        raise ErreurSaisie(f"{maximum} caractères au maximum.", champ)
    return valeur


def _texte_libre(valeur: str, champ: str) -> str:
    valeur = (valeur or "").strip()
    if len(valeur) > LONGUEUR_MAX_TEXTE:
        raise ErreurSaisie(f"{LONGUEUR_MAX_TEXTE} caractères au maximum.", champ)
    return valeur


def _date(valeur: str, champ: str) -> date | None:
    valeur = (valeur or "").strip()
    if not valeur:
        return None
    try:
        return date.fromisoformat(valeur)
    except ValueError as erreur:
        raise ErreurSaisie("Cette date n'est pas valide.", champ) from erreur


def parser_groupes(texte: str) -> list[str]:
    """« P1, P2 » → ["P1", "P2"]. Séparateurs : virgule ou point-virgule. Vide : pas de groupes."""
    noms: list[str] = []
    vus: set[str] = set()
    for morceau in re.split(r"[,;]", texte or ""):
        nom = " ".join(morceau.split())
        if not nom or nom.casefold() in vus:
            continue
        if len(nom) > LONGUEUR_MAX_GROUPE:
            raise ErreurSaisie(f"Un nom de groupe fait {LONGUEUR_MAX_GROUPE} caractères au maximum.", "groupes")
        vus.add(nom.casefold())
        noms.append(nom)
    if len(noms) > NOMBRE_MAX_GROUPES:
        raise ErreurSaisie(f"{NOMBRE_MAX_GROUPES} groupes au maximum.", "groupes")
    return noms


# --- Établissements -----------------------------------------------------------------


def lister(session: Session, annee: AnneeScolaire, aujourd_hui: date | None = None) -> list[Etablissement]:
    """Les établissements de l'année : en cours d'abord, puis à venir, puis terminés."""
    etablissements = session.exec(
        select(Etablissement).where(Etablissement.annee_id == annee.id).order_by(Etablissement.nom)
    ).all()
    return sorted(etablissements, key=lambda e: statut(e, aujourd_hui).rang)


def obtenir(session: Session, annee: AnneeScolaire, identifiant: int) -> Etablissement | None:
    etablissement = session.get(Etablissement, identifiant)
    if etablissement is None or etablissement.annee_id != annee.id:
        return None
    return etablissement


def _verifier_nom_libre(session: Session, annee: AnneeScolaire, nom: str, sauf: int | None = None) -> None:
    for autre in session.exec(select(Etablissement).where(Etablissement.annee_id == annee.id)):
        if autre.id != sauf and autre.nom.casefold() == nom.casefold():
            raise ErreurSaisie("Cet établissement existe déjà.", "nom")


def ajouter(session: Session, annee: AnneeScolaire, nom: str, ville: str = "") -> Etablissement:
    nom = _nom(nom, "Indique le nom de l'établissement.")
    ville = " ".join((ville or "").split())[:LONGUEUR_MAX_NOM]
    _verifier_nom_libre(session, annee, nom)
    etablissement = Etablissement(annee_id=annee.id, nom=nom, ville=ville)
    session.add(etablissement)
    session.commit()
    session.refresh(etablissement)
    return etablissement


def modifier_identite(session: Session, etablissement: Etablissement, nom: str, ville: str) -> None:
    nom = _nom(nom, "Le nom de l'établissement ne peut pas être vide.")
    annee = session.get(AnneeScolaire, etablissement.annee_id)
    _verifier_nom_libre(session, annee, nom, sauf=etablissement.id)
    etablissement.nom = nom
    etablissement.ville = " ".join((ville or "").split())[:LONGUEUR_MAX_NOM]
    session.add(etablissement)
    session.commit()


def modifier_periode(
    session: Session, etablissement: Etablissement, debut: str, fin: str, fin_inconnue: bool
) -> None:
    date_debut = _date(debut, "date_debut")
    date_fin = None if fin_inconnue else _date(fin, "date_fin")
    if date_debut and date_fin and date_fin < date_debut:
        raise ErreurSaisie("La date de fin doit être après la date de début.", "date_fin")
    etablissement.date_debut = date_debut
    etablissement.date_fin = date_fin
    etablissement.fin_inconnue = fin_inconnue
    session.add(etablissement)
    session.commit()


def contacts_par_role(etablissement: Etablissement) -> dict[str, str]:
    textes = {contact.role: contact.texte for contact in etablissement.contacts}
    return {code: textes.get(code, "") for code in CODES_ROLES}


def modifier_contacts(session: Session, etablissement: Etablissement, textes: dict[str, str]) -> None:
    existants = {contact.role: contact for contact in etablissement.contacts}
    for code in CODES_ROLES:
        if code not in textes:
            continue
        texte = " ".join((textes[code] or "").split())[:300]
        contact = existants.get(code)
        if contact is None:
            if texte:
                session.add(Contact(etablissement_id=etablissement.id, role=code, texte=texte))
        else:
            contact.texte = texte
            session.add(contact)
    session.commit()
    session.refresh(etablissement)


def modifier_infos(session: Session, etablissement: Etablissement, texte: str) -> None:
    etablissement.infos_pratiques = _texte_libre(texte, "infos_pratiques")
    session.add(etablissement)
    session.commit()


def supprimer(session: Session, etablissement: Etablissement) -> None:
    session.delete(etablissement)
    session.commit()


# --- Classes et groupes -------------------------------------------------------------


def obtenir_classe(session: Session, etablissement: Etablissement, identifiant: int) -> Classe | None:
    classe = session.get(Classe, identifiant)
    if classe is None or classe.etablissement_id != etablissement.id:
        return None
    return classe


def classes_de_l_annee(session: Session, annee: AnneeScolaire) -> list[Classe]:
    return list(
        session.exec(
            select(Classe)
            .join(Etablissement)
            .where(Etablissement.annee_id == annee.id)
            .order_by(Etablissement.nom, Classe.nom)
        )
    )


def _verifier_classe_libre(etablissement: Etablissement, nom: str, sauf: int | None = None) -> None:
    for autre in etablissement.classes:
        if autre.id != sauf and autre.nom.casefold() == nom.casefold():
            raise ErreurSaisie("Cette classe existe déjà dans cet établissement.", "nom")


def _remplacer_groupes(classe: Classe, noms: list[str]) -> None:
    """Garde les groupes dont le nom ne change pas (et donc leurs données), ajoute les nouveaux."""
    existants = {groupe.nom.casefold(): groupe for groupe in classe.groupes}
    groupes = []
    for ordre, nom in enumerate(noms):
        groupe = existants.pop(nom.casefold(), None) or Groupe(nom=nom)
        groupe.nom = nom
        groupe.ordre = ordre
        groupes.append(groupe)
    classe.groupes = groupes  # les groupes retirés sont supprimés (cascade)


def ajouter_classe(
    session: Session, etablissement: Etablissement, nom: str, groupes: str = "", salles: str = ""
) -> Classe:
    nom = _nom(nom, "Indique le nom de la classe.")
    noms_groupes = parser_groupes(groupes)
    _verifier_classe_libre(etablissement, nom)
    classe = Classe(etablissement_id=etablissement.id, nom=nom, salles=" ".join((salles or "").split())[:300])
    _remplacer_groupes(classe, noms_groupes)
    session.add(classe)
    session.commit()
    session.refresh(etablissement)
    return classe


def modifier_classe(session: Session, classe: Classe, nom: str, groupes: str, salles: str) -> None:
    nom = _nom(nom, "Le nom de la classe ne peut pas être vide.")
    noms_groupes = parser_groupes(groupes)
    _verifier_classe_libre(classe.etablissement, nom, sauf=classe.id)
    classe.nom = nom
    classe.salles = " ".join((salles or "").split())[:300]
    _remplacer_groupes(classe, noms_groupes)
    session.add(classe)
    session.commit()


def supprimer_classe(session: Session, classe: Classe) -> None:
    etablissement = classe.etablissement
    session.delete(classe)
    session.commit()
    if etablissement is not None:
        session.refresh(etablissement)


# --- Textes d'affichage -------------------------------------------------------------


def texte_groupes(classe: Classe) -> str:
    noms = [groupe.nom for groupe in classe.groupes]
    if not noms:
        return "classe entière, sans groupes"
    if len(noms) == 1:
        return f"groupe {noms[0]}"
    return f"groupes {format_fr.liste(noms)}"


def texte_groupes_saisie(classe: Classe) -> str:
    """Les groupes tels qu'on les saisit : « P1, P2 »."""
    return ", ".join(groupe.nom for groupe in classe.groupes)


def fiche(etablissement: Etablissement, aujourd_hui: date | None = None) -> dict:
    """Ce qu'il faut pour afficher un établissement : statut, période, résumé."""
    periode = texte_periode(etablissement, aujourd_hui)
    return {
        "etab": etablissement,
        "statut": statut(etablissement, aujourd_hui),
        "periode": periode,
        "ville_periode": " · ".join(t for t in (etablissement.ville, periode) if t),
        "resume": resume(etablissement),
    }


def resume(etablissement: Etablissement) -> dict[str, str]:
    """Résumé pour les tuiles de la fiche et la liste : classes, groupes, salles."""
    classes = etablissement.classes
    groupes: list[str] = []
    for classe in classes:
        for groupe in classe.groupes:
            if groupe.nom not in groupes:
                groupes.append(groupe.nom)
    salles = [classe.salles for classe in classes if classe.salles]
    return {
        "classes": " · ".join(classe.nom for classe in classes) or "Aucune classe",
        "groupes": " · ".join(groupes) or "—",
        "salles": " · ".join(salles) or "—",
    }
