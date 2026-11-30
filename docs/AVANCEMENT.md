# Avancement de ProfSuivi

Document de reprise pour une nouvelle session de développement. À lire avec `CLAUDE.md` et le cahier des charges (`prive/CAHIER_DES_CHARGES.md`, hors Git).

## Où on en est (30 novembre 2026)

| Lot | Contenu | État |
|---|---|---|
| 1 | Socle : menu, charte, base, sauvegarde/restauration, lanceurs | fait |
| 2 | Assistant de démarrage, établissements, classes, groupes | fait |
| 3 | Référentiel (Bac Pro AGOrA fourni) et suivi par activité | fait |
| 7 | Bibliothèque de cours (import, recherche, statuts, méthodologie) | fait (avancé à la demande de l'utilisateur) |
| 4 | Emploi du temps (A/B) et calendrier (PFMP, vacances, heures prévues) | fait |
| 5 | Cahier de textes et récapitulatif mensuel PDF | **prochain** |
| 6 | Tableau de bord | à faire |
| 8 | IA 1 : générateur, exports Word/PDF, entreprises | à faire |
| 9 | IA 2 : analyse du titulaire, photo d'EDT, séance dans mon style, rattachement auto | à faire |
| 10 | Nouvelle année | à faire |
| 11 | Exports PDF par écran et bilan combiné | à faire |
| 12 | Installation, mises à jour, Paramètres complets, README collègues | à faire |

Tout est sur `main` (un commit par lot). 258 tests `pytest` passent. Migrations : 0001 à 0005.

## Décisions déjà prises (à respecter)

- **Stack** : Python 3.14 géré par `uv`, FastAPI, SQLModel 0.0.50 + Alembic, Jinja2 + HTMX, CSS maison.
- **PDF** : `fpdf2` prévu pour produire les PDF (pas WeasyPrint : bibliothèques système, incompatible avec l'installation en une ligne). Lecture des PDF : `pypdf` (pas `pdfplumber` : sa dépendance `cryptography` n'existe plus en version prête pour les Mac Intel).
- **Dates** : SQLModel 0.0.50 exige des `datetime` avec fuseau → `datetime.now(UTC)`. Les dates simples (`date`) sont locales.
- **Suivi par activité** (9 activités AGOrA), choix de l'utilisateur. Statuts `a_faire`, `en_cours`, `fait_moi`, `fait_titulaire` ; un clic fait avancer (à faire → en cours → fait (moi) → fait (titulaire)). Vue classe entière déduite des groupes (`services/suivi.py`).
- **Établissement** : statut (en cours, à venir, terminé) déduit des dates de remplacement ; alternance A/B (`alternance_ab`, `premiere_semaine_a` = un lundi) portée par l'établissement.
- **Contacts** : un champ texte par rôle (4 rôles fixes).
- **Bibliothèque globale** (survit à la nouvelle année) : `Dossier`, `Seance`, `Fichier` (copié dans `fichiers/cours/<uuid>/`), `StatutSeance` (à faire / en cours / faite par groupe), `SeanceCompetence`. Méthodologie : réglage JSON `methodologie`.
- **Calendrier** : `JourSansCours` (dates incluses), import du calendrier officiel (data.education.gouv.fr : la date de fin est le jour de reprise, exclu, sauf pont d'un jour), jours fériés calculés, `Periode` (PFMP…) par classe ou groupe. Calculs : `services/calendrier.py` (`calculer`, `bilan_etablissement`, `type_semaine`).
- **IA** (lots 8-9) : SDK `anthropic`, modèle `claude-opus-5-5` (lire la skill `claude-api` avant d'écrire le code), clé dans `<dossier de données>/.env`, jamais dans le code ni dans les sauvegardes ; sans clé, les fonctions IA sont grisées avec une explication. Les boutons IA existent déjà, désactivés (« Générer une variante », « Analyser et mettre à jour », « Importer depuis une photo », « Générer une séance dans mon style »).

## Ce qui reste, lot par lot

### Lot 5 : cahier de textes (§4.7 et §6)
- `OccurrenceSeance` générées à partir des créneaux pour chaque date passée (sans jours sans cours ni périodes qui concernent le groupe) ; statut `a_valider`, `faite`, `annulee`.
- « Faite » : séance de la bibliothèque, avancement (en entier / en partie / activité terminée), ce qui a été fait. « Activité terminée » → `suivi.definir(..., statut=FAIT_MOI, source="cahier_textes")` pour le groupe ; mettre aussi le `StatutSeance` à « faite ».
- « Annulée » : motif (grève, sortie scolaire, examen blanc / CCF, absence de ma part, élèves en PFMP, fermeture, autre).
- Événements hors emploi du temps (case « compter dans mes heures », décochée par défaut pour un conseil de classe), historique filtrable, heures faites, badge du nombre de séances à valider.
- Récapitulatif mensuel PDF avec `fpdf2`, dans `fichiers/exports/` (moteur réutilisé au lot 11, polices TTF à embarquer, licence OFL).

### Lot 6 : tableau de bord (§4.3 et §6)
Jauges (référentiel, heures faites / prévues), barres par bloc, alertes (retard : durée moyenne d'une activité depuis `bibliotheque.duree_par_activite`, 6 h par défaut ; équilibre entre groupes : écart > 2 h ou > 1 activité ; séances à valider), chiffres clés, dernières séances, génération rapide, sélecteur classe / groupe. Suivre la maquette (`project/Main.dc.html`).

### Lots 8 à 12
Voir les §4.6, 4.8, 4.10, 4.12, 7 et 8 du cahier des charges. Lot 12 : ne rien publier (push, dépôt GitHub) sans l'accord explicite de l'utilisateur.

## Questions encore ouvertes avec l'utilisateur (§10)
Créneaux du jeudi et du vendredi, date de fin du remplacement, première semaine A, zone de vacances, dates des PFMP : l'utilisateur les saisira lui-même dans l'appli. Compte GitHub et ordinateurs des collègues : à demander au lot 12.

## Vérifier son travail
- `uv run pytest` (fixtures : `client`/`app` = assistant fait ; `client_vierge`/`app_vierge` = premier lancement ; fichiers d'exemple dans `tests/fichiers_exemples.py`).
- Aperçu dans le navigateur : configuration `profsuivi-essai` de `.claude/launch.json` (données d'essai dans `/tmp/profsuivi-essai`).
- Avant chaque commit : contrôle des données personnelles décrit dans `prive/VERIFICATION_DONNEES.md`.
