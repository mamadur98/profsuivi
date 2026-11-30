"""Ma méthodologie de cours : déroulé type, habitudes, supports, séances modèles.

Enregistrée comme réglage (JSON) : elle est globale et survit au passage à une nouvelle année.
"""

from sqlmodel import Session

from ..modeles import Seance
from . import reglages
from .erreurs import ErreurSaisie

CLE = "methodologie"
SUPPORTS = ("Fiche élève", "Diaporama", "Fiche prof", "Trace écrite")
ETAPES_MAX = 20
MODELES_MAX = 3


def lire(session: Session) -> dict:
    donnees = reglages.lire(session, CLE, {}) or {}
    return {
        "habitudes": donnees.get("habitudes", ""),
        "supports": [s for s in donnees.get("supports", []) if s in SUPPORTS],
        "etapes": donnees.get("etapes", []),
        "modeles": [m for m in donnees.get("modeles", []) if session.get(Seance, m)],
    }


def _etape(titre: str, duree: str, description: str, numero: int) -> dict | None:
    titre = " ".join((titre or "").split())[:120]
    description = (description or "").strip()[:2000]
    if not titre and not description and not (duree or "").strip():
        return None  # ligne vide : ignorée
    if not titre:
        raise ErreurSaisie(f"Étape {numero} : donne-lui un titre.", "etapes")
    try:
        duree_min = int(float((duree or "0").replace(",", ".")))
    except ValueError as erreur:
        raise ErreurSaisie(f"Étape {numero} : la durée doit être un nombre de minutes.", "etapes") from erreur
    if not 0 <= duree_min <= 600:
        raise ErreurSaisie(f"Étape {numero} : la durée doit être comprise entre 0 et 600 minutes.", "etapes")
    return {"titre": titre, "duree_min": duree_min, "description": description}


def appliquer_action(etapes: list[dict], action: str) -> list[dict]:
    """« monter:2 », « descendre:0 », « supprimer:1 » ou « ajouter » sur la liste des étapes."""
    etapes = list(etapes)
    if action == "ajouter":
        if len(etapes) >= ETAPES_MAX:
            raise ErreurSaisie(f"{ETAPES_MAX} étapes au maximum.", "etapes")
        return etapes + [{"titre": "", "duree_min": 0, "description": ""}]
    verbe, _, position = action.partition(":")
    if not position.isdigit() or int(position) >= len(etapes):
        return etapes
    i = int(position)
    if verbe == "supprimer":
        del etapes[i]
    elif verbe == "monter" and i > 0:
        etapes[i - 1], etapes[i] = etapes[i], etapes[i - 1]
    elif verbe == "descendre" and i < len(etapes) - 1:
        etapes[i + 1], etapes[i] = etapes[i], etapes[i + 1]
    return etapes


def preparer(
    habitudes: str,
    supports: list[str],
    lignes_etapes: list[tuple[str, str, str]],
    modeles: list[int],
) -> dict:
    """Vérifie et met en forme ce qui a été saisi (sans enregistrer)."""
    etapes = []
    for numero, (titre, duree, description) in enumerate(lignes_etapes, start=1):
        etape = _etape(titre, duree, description, numero)
        if etape:
            etapes.append(etape)
    if len(etapes) > ETAPES_MAX:
        raise ErreurSaisie(f"{ETAPES_MAX} étapes au maximum.", "etapes")
    uniques = []
    for modele in modeles:
        if modele and modele not in uniques:
            uniques.append(modele)
    return {
        "habitudes": (habitudes or "").strip()[:20_000],
        "supports": [s for s in SUPPORTS if s in supports],
        "etapes": etapes,
        "modeles": uniques[:MODELES_MAX],
    }


def enregistrer(session: Session, methodologie: dict) -> None:
    methodologie = dict(methodologie)
    methodologie["etapes"] = [e for e in methodologie["etapes"] if e.get("titre")]
    methodologie["modeles"] = [m for m in methodologie["modeles"] if session.get(Seance, m)]
    reglages.ecrire(session, CLE, methodologie)


def duree_totale(methodologie: dict) -> int:
    return sum(e.get("duree_min", 0) for e in methodologie["etapes"])
