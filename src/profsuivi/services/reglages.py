"""Lecture et écriture des réglages de l'application (valeurs JSON)."""

import json
from typing import Any

from sqlmodel import Session

from ..modeles import Reglage


def lire(session: Session, cle: str, defaut: Any = None) -> Any:
    reglage = session.get(Reglage, cle)
    return json.loads(reglage.valeur) if reglage else defaut


def ecrire(session: Session, cle: str, valeur: Any) -> None:
    reglage = session.get(Reglage, cle) or Reglage(cle=cle, valeur="null")
    reglage.valeur = json.dumps(valeur, ensure_ascii=False)
    session.add(reglage)
    session.commit()
