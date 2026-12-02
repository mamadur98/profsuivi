"""Banque d'entreprises réelles ou fictives, contexte des documents générés (cahier des charges, §4.10)."""

from sqlmodel import Session, func, select

from ..config import Emplacements
from ..modeles import DocumentGenere, Entreprise
from . import ia
from .erreurs import ErreurSaisie

FILTRES = {"toutes": "Toutes", "reelles": "Réelles", "fictives": "Fictives"}
MENTION = "Chiffres fictifs à but pédagogique."
REGLE_REELLE = f"Informations publiques générales uniquement. Les chiffres des exercices sont simplifiés et fictifs, avec la mention « {MENTION} »."
REGLE_FICTIVE = "Tous les chiffres sont inventés ; ceux de « Chiffres de l'entreprise » sont réutilisés d'un document à l'autre."

SCHEMA_REELLE = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ("secteur", "activite", "themes", "regles_chiffres")},
    "required": ["secteur", "activite", "themes", "regles_chiffres"],
    "additionalProperties": False,
}
SCHEMA_FICTIVE = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in ("nom", "secteur", "activite", "themes", "donnees_fictives")},
    "required": ["nom", "secteur", "activite", "themes", "donnees_fictives"],
    "additionalProperties": False,
}


def _texte(valeur: str | None, maximum: int = 2000) -> str:
    return (valeur or "").strip()[:maximum]


def _nom(valeur: str) -> str:
    nom = " ".join((valeur or "").split())[:120]
    if not nom:
        raise ErreurSaisie("Indique le nom de l'entreprise.", "nom")
    return nom


def lister(session: Session, filtre: str = "toutes") -> list[Entreprise]:
    requete = select(Entreprise)
    if filtre == "reelles":
        requete = requete.where(Entreprise.reelle == True)  # noqa: E712
    elif filtre == "fictives":
        requete = requete.where(Entreprise.reelle == False)  # noqa: E712
    return sorted(session.exec(requete), key=lambda e: (not e.fil_rouge, e.nom.casefold()))


def par_nom(session: Session, nom: str) -> Entreprise | None:
    cible = " ".join((nom or "").split()).casefold()
    return next((e for e in session.exec(select(Entreprise)) if e.nom.casefold() == cible), None) if cible else None


def nombre_documents(session: Session) -> dict[int, int]:
    lignes = session.exec(
        select(DocumentGenere.entreprise_id, func.count()).where(DocumentGenere.entreprise_id.is_not(None)).group_by(DocumentGenere.entreprise_id)
    )
    return dict(lignes.all())


def documents(session: Session, entreprise: Entreprise) -> list[DocumentGenere]:
    return list(session.exec(select(DocumentGenere).where(DocumentGenere.entreprise_id == entreprise.id).order_by(DocumentGenere.cree_le.desc())))


def creer(session: Session, nom: str, reelle: bool, **champs: str) -> Entreprise:
    nom = _nom(nom)
    if par_nom(session, nom):
        raise ErreurSaisie(f"« {nom} » est déjà dans ta banque d'entreprises.", "nom")
    entreprise = Entreprise(nom=nom, reelle=reelle, regles_chiffres=REGLE_REELLE if reelle else REGLE_FICTIVE)
    for cle, valeur in champs.items():
        if valeur:
            setattr(entreprise, cle, _texte(valeur))
    session.add(entreprise)
    session.commit()
    session.refresh(entreprise)
    return entreprise


def modifier(session: Session, entreprise: Entreprise, *, nom: str, secteur: str, activite: str, themes: str,
             regles_chiffres: str, donnees_fictives: str, fil_rouge: bool) -> None:  # fmt: skip
    nom = _nom(nom)
    autre = par_nom(session, nom)
    if autre is not None and autre.id != entreprise.id:
        raise ErreurSaisie(f"« {nom} » est déjà dans ta banque d'entreprises.", "nom")
    entreprise.nom = nom
    entreprise.secteur, entreprise.activite, entreprise.themes = _texte(secteur, 300), _texte(activite), _texte(themes, 500)
    entreprise.regles_chiffres, entreprise.donnees_fictives = _texte(regles_chiffres), _texte(donnees_fictives, 5000)
    entreprise.fil_rouge = fil_rouge
    session.add(entreprise)
    session.commit()


def supprimer(session: Session, entreprise: Entreprise) -> None:
    """Les documents générés avec elle sont gardés (ils perdent seulement le lien)."""
    session.delete(entreprise)
    session.commit()


# --- Avec l'IA ----------------------------------------------------------------------


def ajouter_reelle(session: Session, emplacements: Emplacements, nom: str) -> Entreprise:
    """Une entreprise réelle : l'IA complète les informations publiques générales (pas de chiffres)."""
    nom = _nom(nom)
    if par_nom(session, nom):
        raise ErreurSaisie(f"« {nom} » est déjà dans ta banque d'entreprises.", "nom")
    reponse = ia.appeler(emplacements, "completer_entreprise", f"Entreprise : {nom}", SCHEMA_REELLE, effort="low", max_tokens=4000)
    infos = reponse.donnees
    return creer(session, nom, True, secteur=infos["secteur"], activite=infos["activite"], themes=infos["themes"],
                 regles_chiffres=infos["regles_chiffres"] or REGLE_REELLE)  # fmt: skip


def inventer(session: Session, emplacements: Emplacements, theme: str = "") -> Entreprise:
    """Une entreprise fictive inventée par l'IA, avec des chiffres cohérents à réutiliser."""
    existantes = ", ".join(e.nom for e in lister(session, "fictives")) or "aucune"
    demande = f"Thème souhaité : {theme.strip() or 'au choix'}.\nEntreprises fictives déjà inventées (ne pas reprendre ces noms) : {existantes}."
    infos = ia.appeler(emplacements, "inventer_entreprise", demande, SCHEMA_FICTIVE, effort="low", max_tokens=6000).donnees
    nom = infos["nom"]
    if par_nom(session, nom):
        nom = f"{nom} (fictive)"
    return creer(session, nom, False, secteur=infos["secteur"], activite=infos["activite"], themes=infos["themes"],
                 donnees_fictives=infos["donnees_fictives"])  # fmt: skip


def description(entreprise: Entreprise) -> str:
    """Ce que l'IA reçoit sur l'entreprise pour générer un document."""
    lignes = [
        f"Nom : {entreprise.nom}",
        f"Type : {'entreprise réelle (informations publiques générales uniquement, chiffres fictifs)' if entreprise.reelle else 'entreprise fictive'}",
    ]
    for libelle, valeur in (("Secteur", entreprise.secteur), ("Activité", entreprise.activite), ("Thèmes possibles", entreprise.themes),
                            ("Règles sur les chiffres", entreprise.regles_chiffres), ("Chiffres de l'entreprise à réutiliser", entreprise.donnees_fictives)):  # fmt: skip
        if valeur:
            lignes.append(f"{libelle} : {valeur}")
    return "\n".join(lignes)
