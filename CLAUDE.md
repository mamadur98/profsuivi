# ProfSuivi : consignes de développement

Application web locale de suivi pour enseignants : FastAPI, gabarits Jinja2 + HTMX, SQLite (SQLModel + Alembic).

Le cahier des charges complet est dans `prive/CAHIER_DES_CHARGES.md`. Ce dossier est ignoré par Git, car il contient des données personnelles. Le lien vers la maquette de référence figure en tête du cahier.

## Où on en est

**Lire d'abord `docs/AVANCEMENT.md`** : lots faits, décisions prises, ce qui reste (tous les lots sont faits ; publié sur github.com/mamadur98/profsuivi, dépôt public).

## Méthode

- Construire **un lot à la fois** (section 9 du cahier des charges), dans l'ordre de `docs/AVANCEMENT.md`.
- Le 30 novembre 2026, l'utilisateur a autorisé à **enchaîner les lots sans lui redemander son avis**. Pour chaque lot : branche `lot-N-…`, tests qui passent, contrôle des données personnelles (`prive/VERIFICATION_DONNEES.md`), un commit, fusion rapide dans `main`, puis mise à jour de `docs/AVANCEMENT.md`.
- **Ne jamais publier** (push, release, envoi en ligne) sans l'accord explicite de l'utilisateur, à redemander à chaque fois. Le dépôt public est `mamadur98/profsuivi` : son nom de compte y apparaît, c'est voulu ; rien d'autre de personnel.
- L'utilisateur est enseignant, pas développeur : lui expliquer les choses simplement, en français.

## Règles fixes

- **Rien de personnel dans le code** (nom, lycée, classe, emploi du temps) : tout se saisit dans l'appli.
- **Code et données séparés.** Les données vont dans `~/ProfSuivi-donnees/` (ou le dossier indiqué par `PROFSUIVI_DONNEES`), jamais dans le dépôt. `config.preparer()` refuse un dossier de données placé dans le code.
- **Interface en français**, avec tutoiement (comme dans la maquette).
- **Fonctionne hors connexion** : aucun CDN. Les polices et htmx sont servis depuis `static/`.
- **Vocabulaire paramétrable** (bloc, activité, dossier, groupes, semaines A/B) : ne pas écrire « P1 / P2 » en dur.
- Toute action qui modifie des données passe par une requête POST, protégée par `securite.py` (hôte et origine vérifiés).
- Écrans liés à l'année : dépendance `annee_courante` (année active, ou année archivée consultée en lecture seule : les requêtes POST y sont refusées).
- Tant que l'assistant de démarrage n'est pas terminé, les écrans du menu renvoient vers `/demarrage` (dépendance `exiger_demarrage`). Paramètres et `/charte` restent accessibles.
- Après une action, rediriger avec `?ok=<code>` : le message correspondant (dictionnaire `MESSAGES` de `web.py`) s'affiche en haut de la page.
- Champs simples d'une fiche : enregistrement automatique avec HTMX (`hx-trigger="change, input delay:800ms, submit"`), la réponse met à jour l'état « Enregistré » et, via `hx-swap-oob`, les parties de la page qui en dépendent. Le formulaire garde `action`/`method` pour fonctionner sans JavaScript.
- PDF : moteur `services/pdf.py` (fpdf2, polices TTF embarquées de `polices/`), fichiers rangés dans `fichiers/exports/`. Les caractères absents des polices (ex. espace fine insécable) sont remplacés par `pdf.propre`.
- IA : tout passe par `services/ia.py` (`ia.appeler`, consignes dans `prompts/`), avec Claude (SDK `anthropic`) ou un service compatible OpenAI. Lire la skill `claude-api` avant de toucher à la partie Claude. Les tests remplacent `ia._executer` (Claude) ou `ia._requete` (autres services) : jamais de vrai appel.
- `web.page()` calcule la pastille du menu (séances à valider) et synchronise le cahier de textes à chaque page complète.
- Couleurs : variables CSS de `static/css/profsuivi.css`. Composants (jauge, barre, alerte, chiffre clé) : `templates/_composants.html`. Pour les voir tous : page `/charte`.

## Base de données

- Les tables sont dans `src/profsuivi/modeles.py`. **Toute modification demande une migration Alembic**, numérotée, dans `src/profsuivi/migrations/versions/` :

  ```bash
  export PROFSUIVI_DONNEES=/tmp/profsuivi-dev
  uv run alembic upgrade head
  uv run alembic revision --autogenerate --rev-id 0003 -m "lot 3 referentiel"
  ```

  Message sans accent (il sert au nom du fichier). Relire la migration générée avant de la garder.
- Au démarrage, l'appli migre la base si besoin, après une sauvegarde automatique.
- Le test `test_les_modeles_correspondent_aux_migrations` vérifie que les modèles et les migrations concordent.
- Une nouvelle colonne obligatoire sur une table existante a besoin d'un `server_default` (sinon la migration échoue sur une base remplie).
- Pendant une migration, `db.mettre_a_jour_schema` désactive les clés étrangères : sous SQLite, recréer une table supprimerait sinon en cascade les lignes liées. Ne pas retirer cette protection (test `test_mise_a_jour_d_une_base_existante_sans_perte`).
- SQLModel 0.0.50 exige des `datetime` avec fuseau : utiliser `datetime.now(UTC)`.

## Pièges connus

- `aria-current="page"` est réservé au lien actif du menu (un test le compte) ; pour des onglets ou une liste, utiliser `aria-current="true"`.
- HTMX n'affiche pas les réponses 4xx : un enregistrement automatique renvoie ses erreurs avec le statut 200.
- Dans un gabarit inclus (`{% include %}`), les variables doivent porter le nom attendu par ce gabarit (ex. `seance`, pas `s`).
- Dépendances : vérifier qu'elles s'installent sur un Mac Intel sans compilation (pas de `cryptography` récent, par exemple).

## Commandes

- Lancer : `uv run python -m profsuivi` (options : `--port`, `--donnees`, `--sans-navigateur`).
- Tests : `uv run pytest`. Ils utilisent toujours un dossier de données temporaire.
- Aperçu dans le navigateur : configuration `profsuivi-essai` de `.claude/launch.json` (données d'essai dans `/tmp/profsuivi-essai`, jamais le vrai dossier de l'utilisateur).
