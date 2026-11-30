"""Référentiels : lecture et validation du format JSON, installation, export.

Le format est décrit dans referentiels/FORMAT.md.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlmodel import Session, select

from ..modeles import Activite, Bloc, Classe, Competence, Referentiel
from .erreurs import ErreurSaisie

DOSSIER_FOURNIS = Path(__file__).resolve().parent.parent / "referentiels"
FORMAT = "profsuivi-referentiel"
VERSION_FORMAT = 1
TAILLE_MAX = 2 * 1024 * 1024
_IDENTIFIANT = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")


class ReferentielInvalide(ErreurSaisie):
    """Le fichier n'est pas un référentiel valide. Le message s'adresse à l'utilisateur."""


@dataclass(frozen=True)
class ReferentielFourni:
    identifiant: str
    nom: str
    intitule: str
    chemin: Path


# --- Lecture et validation ----------------------------------------------------------


def _texte(objet: dict, cle: str, ou: str, obligatoire: bool = True, maximum: int = 500) -> str:
    valeur = objet.get(cle, "")
    if valeur is None:
        valeur = ""
    if not isinstance(valeur, str):
        raise ReferentielInvalide(f"{ou} : « {cle} » doit être un texte.")
    valeur = " ".join(valeur.split())
    if obligatoire and not valeur:
        raise ReferentielInvalide(f"{ou} : « {cle} » est obligatoire.")
    if len(valeur) > maximum:
        raise ReferentielInvalide(f"{ou} : « {cle} » est trop long ({maximum} caractères au maximum).")
    return valeur


def _liste(objet: dict, cle: str, ou: str, obligatoire: bool = True) -> list:
    valeur = objet.get(cle, [] if not obligatoire else None)
    if not isinstance(valeur, list) or (obligatoire and not valeur):
        raise ReferentielInvalide(f"{ou} : « {cle} » doit être une liste non vide.")
    return valeur


def _objet(valeur: Any, ou: str) -> dict:
    if not isinstance(valeur, dict):
        raise ReferentielInvalide(f"{ou} : un objet {{…}} est attendu.")
    return valeur


def _savoirs(objet: dict, ou: str) -> list[dict[str, str]]:
    savoirs = []
    for numero, element in enumerate(_liste(objet, "savoirs", ou, obligatoire=False), start=1):
        element = _objet(element, f"{ou}, savoir n° {numero}")
        savoirs.append(
            {
                "domaine": _texte(element, "domaine", f"{ou}, savoir n° {numero}", obligatoire=False, maximum=200),
                "contenu": _texte(element, "contenu", f"{ou}, savoir n° {numero}", maximum=4000),
            }
        )
    return savoirs


def _epreuve(objet: dict, ou: str) -> dict | None:
    if objet.get("epreuve") in (None, ""):
        return None
    epreuve = _objet(objet["epreuve"], f"{ou}, épreuve")
    coefficient = epreuve.get("coefficient")
    if coefficient is not None and not isinstance(coefficient, (int, float)):
        raise ReferentielInvalide(f"{ou}, épreuve : « coefficient » doit être un nombre.")
    return {
        "code": _texte(epreuve, "code", f"{ou}, épreuve", obligatoire=False, maximum=40),
        "intitule": _texte(epreuve, "intitule", f"{ou}, épreuve", obligatoire=False),
        "forme": _texte(epreuve, "forme", f"{ou}, épreuve", obligatoire=False, maximum=200),
        "coefficient": coefficient,
    }


def valider(donnees: Any) -> dict:
    """Vérifie un référentiel et renvoie une version nettoyée. Lève ReferentielInvalide sinon."""
    donnees = _objet(donnees, "Fichier")
    if donnees.get("format") != FORMAT:
        raise ReferentielInvalide(
            "Ce fichier n'est pas un référentiel ProfSuivi (« format » doit valoir « profsuivi-referentiel »)."
        )
    if donnees.get("version_format") != VERSION_FORMAT:
        raise ReferentielInvalide(
            "Ce référentiel utilise une version du format que cette version de ProfSuivi ne connaît pas."
        )
    identifiant = _texte(donnees, "identifiant", "Référentiel", maximum=63)
    if not _IDENTIFIANT.match(identifiant):
        raise ReferentielInvalide(
            "Référentiel : « identifiant » ne doit contenir que des lettres minuscules, des chiffres et des tirets."
        )
    propre: dict[str, Any] = {
        "format": FORMAT,
        "version_format": VERSION_FORMAT,
        "identifiant": identifiant,
        "nom": _texte(donnees, "nom", "Référentiel", maximum=120),
        "intitule": _texte(donnees, "intitule", "Référentiel", obligatoire=False),
        "niveau": _texte(donnees, "niveau", "Référentiel", obligatoire=False, maximum=200),
        "source": _texte(donnees, "source", "Référentiel", obligatoire=False),
        "blocs": [],
    }
    codes_blocs: set[str] = set()
    codes_activites: set[str] = set()
    codes_competences: set[str] = set()
    for nb, bloc in enumerate(_liste(donnees, "blocs", "Référentiel"), start=1):
        ou = f"Bloc n° {nb}"
        bloc = _objet(bloc, ou)
        code = _texte(bloc, "code", ou, maximum=40)
        ou = f"Bloc {code}"
        if code in codes_blocs:
            raise ReferentielInvalide(f"{ou} : ce code de bloc apparaît deux fois.")
        codes_blocs.add(code)
        bloc_propre = {
            "code": code,
            "intitule": _texte(bloc, "intitule", ou),
            "pole": _texte(bloc, "pole", ou, obligatoire=False),
            "epreuve": _epreuve(bloc, ou),
            "savoirs": _savoirs(bloc, ou),
            "activites": [],
        }
        for na, activite in enumerate(_liste(bloc, "activites", ou), start=1):
            ou_a = f"{ou}, activité n° {na}"
            activite = _objet(activite, ou_a)
            code_a = _texte(activite, "code", ou_a, maximum=40)
            ou_a = f"Activité {code_a}"
            if code_a in codes_activites:
                raise ReferentielInvalide(f"{ou_a} : ce code d'activité apparaît deux fois.")
            codes_activites.add(code_a)
            activite_propre = {
                "code": code_a,
                "intitule": _texte(activite, "intitule", ou_a),
                "savoirs": _savoirs(activite, ou_a),
                "competences": [],
            }
            for nc, competence in enumerate(_liste(activite, "competences", ou_a, obligatoire=False), start=1):
                ou_c = f"{ou_a}, compétence n° {nc}"
                competence = _objet(competence, ou_c)
                code_c = _texte(competence, "code", ou_c, maximum=40)
                if code_c in codes_competences:
                    raise ReferentielInvalide(f"Compétence {code_c} : ce code apparaît deux fois.")
                codes_competences.add(code_c)
                activite_propre["competences"].append(
                    {
                        "code": code_c,
                        "intitule": _texte(competence, "intitule", f"Compétence {code_c}"),
                        "indicateurs": _texte(competence, "indicateurs", f"Compétence {code_c}", obligatoire=False, maximum=4000),
                    }
                )
            bloc_propre["activites"].append(activite_propre)
        propre["blocs"].append(bloc_propre)
    return propre


def lire(contenu: bytes) -> dict:
    """Lit et valide le contenu d'un fichier JSON de référentiel."""
    if len(contenu) > TAILLE_MAX:
        raise ReferentielInvalide("Ce fichier est trop gros pour être un référentiel (2 Mo au maximum).")
    try:
        donnees = json.loads(contenu.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as erreur:
        raise ReferentielInvalide("Ce fichier n'est pas un fichier JSON lisible.") from erreur
    return valider(donnees)


# --- Référentiels fournis -----------------------------------------------------------


def fournis() -> list[ReferentielFourni]:
    """Les référentiels livrés avec l'application."""
    resultats = []
    for chemin in sorted(DOSSIER_FOURNIS.glob("*.json")):
        donnees = lire(chemin.read_bytes())
        resultats.append(ReferentielFourni(donnees["identifiant"], donnees["nom"], donnees["intitule"], chemin))
    return resultats


def fourni(identifiant: str) -> ReferentielFourni | None:
    return next((r for r in fournis() if r.identifiant == identifiant), None)


# --- Installation, export, suppression ---------------------------------------------


def lister(session: Session) -> list[Referentiel]:
    return list(session.exec(select(Referentiel).order_by(Referentiel.nom)))


def par_identifiant(session: Session, identifiant: str) -> Referentiel | None:
    return session.exec(select(Referentiel).where(Referentiel.identifiant == identifiant)).first()


def installer(session: Session, donnees: dict) -> Referentiel:
    """Enregistre un référentiel validé (voir valider). Refuse un identifiant déjà installé."""
    if par_identifiant(session, donnees["identifiant"]):
        raise ReferentielInvalide(
            f"Le référentiel « {donnees['nom']} » ({donnees['identifiant']}) est déjà installé."
        )
    referentiel = Referentiel(
        identifiant=donnees["identifiant"],
        nom=donnees["nom"],
        intitule=donnees.get("intitule", ""),
        niveau=donnees.get("niveau", ""),
        source=donnees.get("source", ""),
    )
    for ob, bloc in enumerate(donnees["blocs"]):
        bloc_ligne = Bloc(
            code=bloc["code"],
            intitule=bloc["intitule"],
            ordre=ob,
            pole=bloc.get("pole", ""),
            epreuve_json=json.dumps(bloc.get("epreuve"), ensure_ascii=False),
            savoirs_json=json.dumps(bloc.get("savoirs", []), ensure_ascii=False),
        )
        for oa, activite in enumerate(bloc["activites"]):
            activite_ligne = Activite(
                code=activite["code"],
                intitule=activite["intitule"],
                ordre=oa,
                savoirs_json=json.dumps(activite.get("savoirs", []), ensure_ascii=False),
            )
            activite_ligne.competences = [
                Competence(code=c["code"], intitule=c["intitule"], ordre=oc, indicateurs=c.get("indicateurs", ""))
                for oc, c in enumerate(activite["competences"])
            ]
            bloc_ligne.activites.append(activite_ligne)
        referentiel.blocs.append(bloc_ligne)
    session.add(referentiel)
    session.commit()
    session.refresh(referentiel)
    return referentiel


def installer_fourni(session: Session, identifiant: str) -> Referentiel:
    """Installe un référentiel fourni, ou renvoie celui qui est déjà installé."""
    deja = par_identifiant(session, identifiant)
    if deja:
        return deja
    source = fourni(identifiant)
    if source is None:
        raise ReferentielInvalide("Ce référentiel n'est pas fourni avec l'application.")
    return installer(session, lire(source.chemin.read_bytes()))


def exporter(referentiel: Referentiel) -> dict:
    """Le référentiel au format JSON partageable."""
    return {
        "format": FORMAT,
        "version_format": VERSION_FORMAT,
        "identifiant": referentiel.identifiant,
        "nom": referentiel.nom,
        "intitule": referentiel.intitule,
        "niveau": referentiel.niveau,
        "source": referentiel.source,
        "blocs": [
            {
                "code": bloc.code,
                "intitule": bloc.intitule,
                "pole": bloc.pole,
                "epreuve": json.loads(bloc.epreuve_json),
                "savoirs": json.loads(bloc.savoirs_json),
                "activites": [
                    {
                        "code": activite.code,
                        "intitule": activite.intitule,
                        "savoirs": json.loads(activite.savoirs_json),
                        "competences": [
                            {"code": c.code, "intitule": c.intitule, "indicateurs": c.indicateurs}
                            for c in activite.competences
                        ],
                    }
                    for activite in bloc.activites
                ],
            }
            for bloc in referentiel.blocs
        ],
    }


def supprimer(session: Session, referentiel: Referentiel) -> None:
    """Supprime le référentiel et le suivi qui en dépend ; les classes n'ont plus de référentiel."""
    for classe in session.exec(select(Classe).where(Classe.referentiel_id == referentiel.id)):
        classe.referentiel_id = None
        session.add(classe)
    session.delete(referentiel)
    session.commit()


def associer(session: Session, classe: Classe, referentiel: Referentiel | None) -> None:
    classe.referentiel_id = referentiel.id if referentiel else None
    session.add(classe)
    session.commit()


def associer_aux_classes_sans_referentiel(session: Session, classes: list[Classe], referentiel: Referentiel) -> int:
    nombre = 0
    for classe in classes:
        if classe.referentiel_id is None:
            classe.referentiel_id = referentiel.id
            session.add(classe)
            nombre += 1
    session.commit()
    return nombre


def compter(referentiel: Referentiel) -> dict[str, int]:
    activites = [a for b in referentiel.blocs for a in b.activites]
    return {
        "blocs": len(referentiel.blocs),
        "activites": len(activites),
        "competences": sum(len(a.competences) for a in activites),
    }


def nom_fichier_export(referentiel: Referentiel) -> str:
    return f"referentiel-{referentiel.identifiant}.json"


def options_activites(session: Session) -> list[tuple[str, list[tuple[int, str]]]]:
    """Les activités de tous les référentiels installés, groupées par bloc (pour les listes déroulantes)."""
    options = []
    plusieurs = len(lister(session)) > 1
    for referentiel in lister(session):
        for bloc in referentiel.blocs:
            prefixe = f"{referentiel.nom} · " if plusieurs else ""
            options.append(
                (f"{prefixe}{bloc.code} · {bloc.intitule}", [(a.id, f"{a.code} · {a.intitule}") for a in bloc.activites])
            )
    return options
