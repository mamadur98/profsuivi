"""Vocabulaire paramétrable : les mots « bloc », « activité » et « dossier » peuvent être remplacés
(par exemple « pôle », « situation », « séquence ») pour un autre diplôme ou une autre matière."""

from sqlmodel import Session

from . import reglages

CLE = "vocabulaire"
DEFAUT = {"bloc": "Bloc", "activite": "Activité", "dossier": "Dossier"}
PLURIELS = {"Activité": "Activités"}


def lire(session: Session) -> dict[str, str]:
    enregistre = reglages.lire(session, CLE, {}) or {}
    return {cle: (enregistre.get(cle) or defaut) for cle, defaut in DEFAUT.items()}


def enregistrer(session: Session, valeurs: dict[str, str]) -> None:
    propres = {}
    for cle, defaut in DEFAUT.items():
        mot = " ".join((valeurs.get(cle) or "").split())[:30]
        propres[cle] = (mot[:1].upper() + mot[1:]) if mot else defaut
    reglages.ecrire(session, CLE, propres)


def pluriel(mot: str) -> str:
    return PLURIELS.get(mot, mot if mot.endswith(("s", "x")) else mot + "s")
