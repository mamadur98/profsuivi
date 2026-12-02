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
| 8 | IA 1 : générateur, exports Word/PDF, entreprises | fait |
| 9 | IA 2 : analyse du titulaire, photo d'EDT, séance dans mon style, rattachement auto | fait |
| 10 | Nouvelle année | fait |
| 11 | Exports PDF par écran et bilan combiné | fait |
| 12 | Installation, mises à jour, Paramètres complets, README collègues | **prochain** |

Tout est sur `main` (un commit par lot). 355 tests `pytest` passent. Migrations : 0001 à 0007.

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
- **Exports PDF** (`services/bilan.py`, `routes/exports.py`, lot 11) : bouton « Exporter en PDF » sur Suivi (classe, vue, bloc affichés), Cahier de textes (établissement, groupe, mois) et Calendrier ; panneau « Exporter un bilan PDF » du tableau de bord (`<details>`, marche sans JavaScript) : parties, période (`bilan.bornes` : remplacement, mois, trimestre civil, dates), classe entière ou groupe, modèle (complet ; passation : reste à faire, 10 dernières séances, documents générés ; direction : synthèse, sans tableaux détaillés). Page de garde, sommaire (`insert_toc_placeholder`, signets PDF), jauges dessinées, nom de la partie en haut de page. Fichiers dans `fichiers/exports/`, « derniers exports » sous le panneau, téléchargement `/exports/fichiers/<nom>` (seulement les fichiers listés). Les exports passent par `annee_affichee` : possibles aussi sur une année archivée.
- **IA** (`services/ia.py`, lot 8) : SDK `anthropic` 2.x (installé sans compilation sur Mac Intel), modèle `claude-opus-5-5`, réflexion adaptative par défaut (paramètre `thinking` omis), `output_config.effort` (`medium` pour les documents, `low` pour les entreprises), réponses JSON par `output_config.format` (schéma imposé), streaming (`client.beta.messages.stream` + `get_final_message`), refus des filtres de sécurité rejoués par l'API (`fallbacks="default"`, beta `server-side-fallback-2026-07-01`). Consignes dans `prompts/<fonction>.md`. Erreurs traduites en français (`ErreurIA`, `SansCle`). Clé dans `<dossier de données>/.env` (droits 600), jamais dans les sauvegardes ; « Tester la clé » lit le modèle (`models.retrieve`, gratuit). Sans clé : `ia_active` faux dans tous les gabarits, boutons IA grisés. **Tests** : remplacer `ia._executer` (aucun vrai appel).
- **Générateur** (`services/generateur.py`) : `Demande` (type, source `a:`/`d:`/`b:`/`s:`, format, durée, barème, entreprise réelle / fictive / aucune, corrigé, sujets A/B, version adaptée). Message envoyé : demande, réglages, extrait du référentiel (compétences), texte des cours (150 000 caractères au plus, signalé si raccourci), méthodologie, entreprise. `DocumentGenere` garde sujet, sujet B, version adaptée et corrigé en Markdown (`services/markdown.py` : aperçu HTML échappé, Word, PDF). Entreprise réelle : mention « Chiffres fictifs à but pédagogique. » ajoutée d'office ; entreprise proposée ou inventée par l'IA : ajoutée à la banque ; fictive : ses chiffres (`donnees_fictives`) sont renvoyés à chaque document. Exports dans `fichiers/generes/`. L'entreprise « fil rouge » est proposée d'office. « Générer une variante » (bibliothèque) ouvre le générateur avec la séance comme source. Onglet « Documents générés » dans la bibliothèque.
- **Entreprises** (`services/entreprises.py`) : banque globale ; ajout réelle (l'IA complète les infos publiques, sans chiffres), fictive inventée par l'IA, ou ajout sans IA.
- **Nouvelle année** (`services/nouvelle_annee.py`, lot 10) : bouton du menu → `/nouvelle-annee` (sauvegarde automatique « avant-nouvelle-annee », puis archivage : `active=False, archivee=True`). Les données de l'année archivée restent dans la base ; la nouvelle année démarre vide et l'assistant de démarrage se rouvre (`demarrage_termine` remis à faux). À garder (cochés par défaut) : bibliothèque, documents générés, référentiel (associé aux classes reprises), entreprises, méthodologie ; ce qui est décoché est supprimé, sauf les référentiels (l'archive en a besoin). Option « reprendre mes établissements et mes classes » (noms, groupes, salles, contacts, infos pratiques). Consultation d'une année archivée : Paramètres › Années scolaires, cookie `profsuivi_annee` lu par `annee_courante` ; toute requête qui modifie une donnée de l'année lève `LectureSeule` (page 403) ; bandeau « Revenir à l'année en cours ». `cahier.synchroniser` ne touche pas une année archivée.
- **IA, partie 2** (`services/assistants.py`, lot 9) : rien n'est appliqué sans validation. Analyse du titulaire : texte (et fichier Word/PDF/PowerPoint joint, ajouté aux notes, ou photo JPEG/PNG envoyée comme image) → tableau « ce que l'IA a compris » (statut actuel, proposé, évaluée, extrait) → « Valider » applique les lignes cochées (source `analyse_ia`, pour la vue choisie). Photo d'emploi du temps : créneaux lus → tableau modifiable, classes et groupes rapprochés des miens (`assistants.rapprocher`), seuls ceux-là cochés → enregistrement (aucun si une ligne gardée est invalide). Rattachement : « Proposer l'activité et les compétences » sur la fiche d'une séance pré-remplit le formulaire, à enregistrer. Séance dans mon style (`/bibliotheque/style`) : méthodologie + texte des séances modèles → fiche prof et fiche élève en Word, nouvelle séance ou ajoutées à une séance existante (anciens fichiers gardés). Photos : 5 Mo au plus (`ia.bloc_image`).

## Ce qui reste, lot par lot

### Lot 12
Voir le §8 du cahier des charges. Lot 12 : ne rien publier (push, dépôt GitHub) sans l'accord explicite de l'utilisateur.

## Questions encore ouvertes avec l'utilisateur (§10)
Créneaux du jeudi et du vendredi, date de fin du remplacement, première semaine A, zone de vacances, dates des PFMP : l'utilisateur les saisira lui-même dans l'appli. Compte GitHub et ordinateurs des collègues : à demander au lot 12.

## Vérifier son travail
- `uv run pytest` (fixtures : `client`/`app` = assistant fait ; `client_vierge`/`app_vierge` = premier lancement ; fichiers d'exemple dans `tests/fichiers_exemples.py`).
- Aperçu dans le navigateur : configuration `profsuivi-essai` de `.claude/launch.json` (données d'essai dans `/tmp/profsuivi-essai`).
- Avant chaque commit : contrôle des données personnelles décrit dans `prive/VERIFICATION_DONNEES.md`.
