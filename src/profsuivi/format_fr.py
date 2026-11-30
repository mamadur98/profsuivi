"""Mise en forme en français : dates, tailles, listes."""

from datetime import date, datetime

MOIS = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)  # fmt: skip
MOIS_COURTS = (
    "janv.", "févr.", "mars", "avr.", "mai", "juin",
    "juil.", "août", "sept.", "oct.", "nov.", "déc.",
)  # fmt: skip


def jour(moment: date) -> str:
    """« 1er janvier 2027 », « 5 janvier 2027 »."""
    numero = "1er" if moment.day == 1 else str(moment.day)
    return f"{numero} {MOIS[moment.month - 1]} {moment.year}"


def date_heure(moment: datetime) -> str:
    """« 30 nov. 2026 à 16 h 05 »."""
    return f"{moment.day} {MOIS_COURTS[moment.month - 1]} {moment.year} à {moment.hour} h {moment.minute:02d}"


def heure(moment: datetime) -> str:
    """« 16 h 05 »."""
    return f"{moment.hour} h {moment.minute:02d}"


def taille(octets: int) -> str:
    """« 512 octets », « 1,4 Mo »…"""
    if octets < 1024:
        return f"{octets} octets"
    valeur = octets / 1024
    for unite in ("Ko", "Mo", "Go"):
        if valeur < 1024 or unite == "Go":
            break
        valeur /= 1024
    return f"{valeur:.1f} {unite}".replace(".", ",")


def duree(minutes: int | float) -> str:
    """« 2 h », « 1 h 30 », « 45 min »."""
    minutes = int(round(minutes or 0))
    heures, reste = divmod(minutes, 60)
    if not heures:
        return f"{reste} min"
    return f"{heures} h" + (f" {reste:02d}" if reste else "")


def liste(elements: list[str]) -> str:
    """« A », « A et B », « A, B et C »."""
    elements = [e for e in elements if e]
    if len(elements) <= 1:
        return "".join(elements)
    return ", ".join(elements[:-1]) + " et " + elements[-1]
