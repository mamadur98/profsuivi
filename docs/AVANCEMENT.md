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
| 5 | Cahier de textes et récapitulatif mensuel PDF | fait |
| 6 | Tableau de bord | fait |
| 8 | IA 1 : générateur, exports Word/PDF, entreprises | **prochain** |
| 9 | IA 2 : analyse du titulaire, photo d'EDT, séance dans mon style, rattachement auto | à faire |
| 10 | Nouvelle année | à faire |
| 11 | Exports PDF par écran et bilan combiné | à faire |
| 12 | Installation, mises à jour, Paramètres complets, README collègues | à faire |

Tout est sur `main` (un commit par lot). 301 tests `pytest` passent. Migrations : 0001 à 0006.

## Décisions déjà prises (à respecter)

- **Stack** : Python 3.14 géré par `uv`, FastAPI, SQLModel 0.0.50 + Alembic, Jinja2 + HTMX, CSS maison.
- **PDF** : `fpdf2` prévu pour produire les PDF (pas WeasyPrint : bibliothèques système, incompatible avec l'installation en une ligne). Lecture des PDF : `pypdf` (pas `pdfplumber` : sa dépendance `cryptography` n'existe plus en version prête pour les Mac Intel).
- **Dates** : SQLModel 0.0.50 exige des `datetime` avec fuseau → `datetime.now(UTC)`. Les dates simples (`date`) sont locales.
- **Suivi par activité** (9 activités AGOrA), choix de l'utilisateur. Statuts `a_faire`, `en_cours`, `fait_moi`, `fait_titulaire` ; un clic fait avancer (à faire → en cours → fait (moi) → fait (titulaire)). Vue classe entière déduite des groupes (`services/suivi.py`).
- **Établissement** : statut (en cours, à venir, terminé) déduit des dates de remplacement ; alternance A/B (`alternance_ab`, `premiere_semaine_a` = un lundi) portée par l'établissement.
- **Contacts** : un champ texte par rôle (4 rôles fixes).
- **Bibliothèque globale** (survit à la nouvelle année) : `Dossier`, `Seance`, `Fichier` (copié dans `fichiers/cours/<uuid>/`), `StatutSeance` (à faire / en cours / faite par groupe), `SeanceCompetence`. Méthodologie : réglage JSON `methodologie`.
- **Calendrier** : `JourSansCours` (dates incluses), import du calendrier officiel (data.education.gouv.fr : la date de fin est le jour de reprise, exclu, sauf pont d'un jour), jours fériés calculés, `Periode` (PFMP…) par classe ou groupe. Calculs : `services/calendrier.py` (`calculer`, `bilan_etablissement`, `type_semaine`).
- **Cahier de textes** (`services/cahier.py`) : `OccurrenceSeance` (une séance de l'emploi du temps à une date ; horaires, intitulé et groupe recopiés du créneau pour garder un historique juste) et `EvenementHorsEDT` (rattaché à l'établissement, classe ou groupe facultatifs). `cahier.synchroniser` crée les séances passées (créneau terminé, y compris aujourd'hui) avec les mêmes règles que les heures prévues (`calendrier.parcourir`) et retire celles encore « à valider » qui n'ont plus lieu d'être ; il est appelé à chaque affichage de page complète par `web.badges` (pastille du menu). Séance faite : l'activité « à faire » passe « en cours », « activité terminée » la passe « Fait (moi) » (source `cahier_textes`), et le `StatutSeance` de la bibliothèque suit. « Remettre à valider » ne touche pas au suivi. Proposition de la séance prévue : la suivante du dossier après la dernière séance faite par le même groupe sur le même type de créneau (la même si « en partie »).
- **PDF** (`services/pdf.py`) : `DocumentPDF` (fpdf2) avec en-tête, pied de page numéroté, titres, tuiles de chiffres, tableaux sur plusieurs pages, jauge en anneau et barre (prêtes pour le lot 11). Polices TTF dans `polices/` (converties des woff2, licence OFL). Fichiers dans `fichiers/exports/`, noms ASCII (`pdf.nom_de_fichier`). Récap mensuel : `services/exports.recap_mensuel`.
- **Tableau de bord** (`services/tableau.py`) : sélecteur « classe entière / groupe » (`?vue=c:<classe>` ou `g:<groupe>` ; un groupe voit aussi les séances de sa classe entière). Retard : heures prévues de demain à la fin du remplacement, réparties sur les activités restantes dans l'ordre du référentiel (durée moyenne = `bibliotheque.duree_par_activite`, 6 h par défaut) ; calculé groupe par groupe en vue classe entière. Équilibre : écart d'heures faites > 2 h ou d'activités « fait (moi) » > 1, cause = dernière annulation du groupe en retard. « Contrôles générés » vaut 0 jusqu'au lot 8 (`tableau.compter_controles` à brancher sur `DocumentGenere`). « Exporter un bilan PDF » est grisé jusqu'au lot 11. « Générer rapidement » envoie `GET /generateur?demande=…` (à pré-remplir au lot 8).
- **IA** (lots 8-9) : SDK `anthropic`, modèle `claude-opus-5-5` (lire la skill `claude-api` avant d'écrire le code), clé dans `<dossier de données>/.env`, jamais dans le code ni dans les sauvegardes ; sans clé, les fonctions IA sont grisées avec une explication. Les boutons IA existent déjà, désactivés (« Générer une variante », « Analyser et mettre à jour », « Importer depuis une photo », « Générer une séance dans mon style »).

## Ce qui reste, lot par lot

### Lots 8 à 12
Voir les §4.6, 4.8, 4.10, 4.12, 7 et 8 du cahier des charges. Lot 12 : ne rien publier (push, dépôt GitHub) sans l'accord explicite de l'utilisateur.

## Questions encore ouvertes avec l'utilisateur (§10)
Créneaux du jeudi et du vendredi, date de fin du remplacement, première semaine A, zone de vacances, dates des PFMP : l'utilisateur les saisira lui-même dans l'appli. Compte GitHub et ordinateurs des collègues : à demander au lot 12.

## Vérifier son travail
- `uv run pytest` (fixtures : `client`/`app` = assistant fait ; `client_vierge`/`app_vierge` = premier lancement ; fichiers d'exemple dans `tests/fichiers_exemples.py`).
- Aperçu dans le navigateur : configuration `profsuivi-essai` de `.claude/launch.json` (données d'essai dans `/tmp/profsuivi-essai`).
- Avant chaque commit : contrôle des données personnelles décrit dans `prive/VERIFICATION_DONNEES.md`.
