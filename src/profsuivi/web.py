"""Rendu des pages HTML (gabarits Jinja2) et messages de confirmation."""

from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.templating import Jinja2Templates
from sqlmodel import Session

from . import __version__, format_fr
from .navigation import ECRANS, PARAMETRES, est_actif
from .services import ia, vocabulaire

DOSSIER_GABARITS = Path(__file__).resolve().parent / "templates"

# Messages affichés après une action, choisis par le paramètre « ?ok=… » de l'adresse.
MESSAGES: dict[str, tuple[str, str]] = {
    "restauration_ok": ("Sauvegarde restaurée", "Tes données ont été remplacées par celles de la sauvegarde."),
    "profil_enregistre": ("Profil enregistré", ""),
    "demarrage_termine": ("C'est prêt !", "Ton année est configurée. Les autres écrans arrivent au fil des lots."),
    "etablissement_ajoute": ("Établissement ajouté", "Complète sa fiche : période, classes, contacts, infos pratiques."),
    "etablissement_supprime": ("Établissement supprimé", ""),
    "classe_ajoutee": ("Classe ajoutée", ""),
    "classe_modifiee": ("Classe modifiée", ""),
    "classe_supprimee": ("Classe supprimée", ""),
    "enregistre": ("Modifications enregistrées", ""),
    "referentiel_installe": ("Référentiel installé", "Il est associé aux classes qui n'avaient pas encore de référentiel."),
    "referentiel_associe": ("Référentiel associé à la classe", ""),
    "referentiel_supprime": ("Référentiel supprimé", ""),
    "cours_importes": ("Cours importés", "Tu peux modifier chaque séance : titre, durée, fichiers, compétences."),
    "seance_enregistree": ("Séance enregistrée", ""),
    "seance_supprimee": ("Séance supprimée", ""),
    "fichiers_ajoutes": ("Fichiers ajoutés", ""),
    "fichier_supprime": ("Fichier retiré", ""),
    "fichier_deplace": ("Fichier déplacé", ""),
    "dossier_enregistre": ("Dossier enregistré", ""),
    "dossier_supprime": ("Dossier supprimé", ""),
    "methodologie_enregistree": ("Méthodologie enregistrée", ""),
    "creneau_ajoute": ("Créneau ajouté", ""),
    "creneau_modifie": ("Créneau modifié", ""),
    "creneau_supprime": ("Créneau supprimé", ""),
    "alternance_enregistree": ("Alternance enregistrée", ""),
    "periode_ajoutee": ("Période ajoutée", ""),
    "periode_supprimee": ("Période supprimée", ""),
    "vacances_importees": ("Calendrier officiel importé", "Les vacances de ta zone sont enregistrées."),
    "vacances_ajoutees": ("Période sans cours ajoutée", ""),
    "vacances_supprimees": ("Période sans cours supprimée", ""),
    "seance_pointee": ("Séance pointée", ""),
    "seance_a_valider": ("Séance remise à valider", ""),
    "evenement_ajoute": ("Événement ajouté", ""),
    "evenement_supprime": ("Événement supprimé", ""),
    "document_genere": ("Document généré", "Relis-le : tu peux l'exporter en Word pour le modifier."),
    "document_supprime": ("Document supprimé", ""),
    "entreprise_ajoutee": ("Entreprise ajoutée", "Vérifie sa fiche et complète-la si besoin."),
    "entreprise_supprimee": ("Entreprise supprimée", ""),
    "cle_enregistree": ("Clé Claude enregistrée", "Les fonctions IA sont activées. Tu peux tester la clé."),
    "ia_enregistree": ("Service d'IA enregistré", "Les fonctions IA sont activées. Clique sur « Tester » pour vérifier."),
    "cle_supprimee": ("Réglages de l'IA effacés", "Les fonctions IA sont grisées."),
    "suivi_mis_a_jour": ("Suivi mis à jour", "Tu peux corriger chaque ligne dans le tableau."),
    "creneaux_importes": ("Créneaux importés", "Vérifie-les dans la grille ; un clic sur un créneau permet de le corriger."),
    "seance_style": ("Séance préparée dans ton style", "La fiche prof et la fiche élève sont en Word : relis-les avant de les utiliser."),
}

gabarits = Jinja2Templates(directory=str(DOSSIER_GABARITS))
gabarits.env.globals.update(
    navigation=ECRANS,
    ecran_parametres=PARAMETRES,
    version=__version__,
    est_actif=est_actif,
)
gabarits.env.filters["pluriel"] = vocabulaire.pluriel
gabarits.env.filters.update(
    date_fr=format_fr.date_heure,
    jour=format_fr.jour,
    heure=format_fr.heure,
    taille=format_fr.taille,
    duree=format_fr.duree,
)


def badges(request: Request) -> dict[str, int]:
    """Pastilles du menu : le nombre de séances à valider du cahier de textes.

    Les séances passées de l'emploi du temps sont générées à cette occasion : le compte est
    toujours à jour, quel que soit l'écran ouvert. Rien pour une réponse HTMX partielle.
    """
    if request.headers.get("HX-Request") == "true" or not hasattr(request.app.state, "moteur"):
        return {}
    from .services import cahier  # import ici : les services n'ont pas besoin de web.py
    from .services.annee import annee_active, demarrage_termine

    with Session(request.app.state.moteur) as session:
        annee = annee_active(session)
        if annee is None or not demarrage_termine(session):
            return {}
        cahier.synchroniser(session, annee)
        return {"/cahier-de-textes": cahier.nombre_a_valider(session, annee)}


def vocabulaire_de(request: Request) -> dict[str, str]:
    if not hasattr(request.app.state, "moteur"):
        return dict(vocabulaire.DEFAUT)
    with Session(request.app.state.moteur) as session:
        return vocabulaire.lire(session)


def annee_consultee(request: Request):
    """L'année archivée consultée en lecture seule (cookie), pour le bandeau en haut des pages."""
    from .services import nouvelle_annee

    if not request.cookies.get(nouvelle_annee.COOKIE) or not hasattr(request.app.state, "moteur"):
        return None
    with Session(request.app.state.moteur) as session:
        return nouvelle_annee.archivee(session, request.cookies.get(nouvelle_annee.COOKIE))


def page(request: Request, gabarit: str, contexte: dict[str, Any] | None = None, status_code: int = 200):
    complet = {
        "chemin": request.url.path,
        "badges": badges(request),
        "consultation": annee_consultee(request),
        "voc": vocabulaire_de(request),
        "ia_active": hasattr(request.app.state, "emplacements") and ia.disponible(request.app.state.emplacements),
        "flash": MESSAGES.get(request.query_params.get("ok", "")),
        "erreurs": {},
        "valeurs": {},
        **(contexte or {}),
    }
    return gabarits.TemplateResponse(request, gabarit, complet, status_code=status_code)
