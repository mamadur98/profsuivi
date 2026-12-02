"""Écrans du menu latéral, dans l'ordre du cahier des charges."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Ecran:
    chemin: str
    titre: str
    lot: int
    resume: str
    contenu: tuple[str, ...] = ()
    construit: bool = False  # False : l'écran affiche « à venir, lot N »


ECRANS: tuple[Ecran, ...] = (
    Ecran(
        "/",
        "Tableau de bord",
        6,
        "La vue d'ensemble de ton remplacement, mise à jour à chaque séance validée.",
        (
            "Jauge de progression du référentiel : fait par le titulaire, fait par moi, reste à faire",
            "Jauge des heures faites et prévues, avec le détail par groupe",
            "Alertes : retard sur le programme, équilibre entre groupes, séances à valider",
            "Chiffres clés, dernières séances et génération rapide",
        ),
        construit=True,
    ),
    Ecran(
        "/emploi-du-temps",
        "Emploi du temps",
        4,
        "Tes créneaux de la semaine, avec l'alternance semaine A / semaine B.",
        (
            "Vue de la semaine, du lundi au vendredi, avec bascule A / B",
            "Créneaux colorés par groupe, avec horaires et salle",
            "Saisie manuelle des créneaux, ou import depuis une photo",
            "Totaux d'heures de la semaine",
        ),
        construit=True,
    ),
    Ecran(
        "/referentiel",
        "Suivi du référentiel",
        3,
        "Où en est chaque groupe dans les blocs, activités et compétences.",
        (
            "Tableau des activités par bloc, avec statut et évaluation",
            "Suivi séparé pour chaque groupe",
            "Analyse du texte du titulaire par l'IA, que tu valides avant qu'elle s'applique",
            "Jauges par bloc",
        ),
        construit=True,
    ),
    Ecran(
        "/generateur",
        "Générateur",
        8,
        "Des documents prêts à l'emploi, générés à partir de tes cours.",
        (
            "Exercices, fiches d'activité, contrôles et sujets type examen",
            "Contexte d'entreprise réelle ou fictive",
            "Corrigé et barème, sujets A / B, version adaptée",
            "Export Word et PDF",
        ),
        construit=True,
    ),
    Ecran(
        "/cahier-de-textes",
        "Cahier de textes",
        5,
        "Tes séances validées au fur et à mesure, et le compte exact de tes heures.",
        (
            "Séances passées à valider : faite, ou annulée avec son motif",
            "Événements hors emploi du temps : conseils de classe, rattrapages…",
            "Historique filtrable par groupe et par mois",
            "Récapitulatif mensuel des heures en PDF",
        ),
        construit=True,
    ),
    Ecran(
        "/bibliotheque",
        "Bibliothèque de cours",
        7,
        "Tes séances déjà préparées, rangées et faciles à retrouver.",
        (
            "Import de cours Word, PDF et PowerPoint",
            "Rangement par activité, par dossier et par séance",
            "Recherche dans le texte des cours",
            "Ta méthodologie de cours, pour que l'IA imite ton style",
        ),
        construit=True,
    ),
    Ecran(
        "/calendrier",
        "Calendrier & stages",
        4,
        "Les dates qui comptent pour calculer tes heures prévues.",
        (
            "Période de remplacement",
            "Stages (PFMP) et autres périodes sans cours",
            "Vacances scolaires et jours fériés, selon la zone",
            "Calcul des heures prévues",
        ),
        construit=True,
    ),
    Ecran(
        "/entreprises",
        "Entreprises",
        8,
        "Les entreprises réelles ou fictives qui servent de contexte à tes documents.",
        (
            "Banque d'entreprises réelles et fictives",
            "Fiche de chaque entreprise : secteur, thèmes, règles sur les chiffres",
            "Entreprise « fil rouge » réutilisable sur plusieurs séances",
            "Documents générés avec chaque entreprise",
        ),
        construit=True,
    ),
    Ecran(
        "/etablissements",
        "Établissements",
        2,
        "Tes établissements, leurs classes et les informations pratiques.",
        (
            "Établissements avec leur statut : en cours, à venir, terminé",
            "Classes, groupes et salles",
            "Contacts utiles et infos pratiques",
            "Assistant de démarrage au premier lancement",
        ),
        construit=True,
    ),
)

PARAMETRES = Ecran(
    "/parametres",
    "Paramètres",
    1,
    "Profil, sauvegarde, restauration et informations sur l'application.",
    construit=True,
)

LOT_NOUVELLE_ANNEE = 10


def est_actif(ecran: Ecran, chemin: str) -> bool:
    """Vrai si la page affichée appartient à cet écran (pour surligner le menu)."""
    if ecran.chemin == "/":
        return chemin == "/"
    return chemin == ecran.chemin or chemin.startswith(ecran.chemin + "/")
