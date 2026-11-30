# ProfSuivi : consignes de développement

Application web locale de suivi pour enseignants : FastAPI, gabarits Jinja2 + HTMX, SQLite (SQLModel + Alembic).

Le cahier des charges complet est dans `prive/CAHIER_DES_CHARGES.md`. Ce dossier est ignoré par Git, car il contient des données personnelles. Le lien vers la maquette de référence figure en tête du cahier.

## Méthode

- Construire **un lot à la fois** (section 9 du cahier des charges) et attendre que l'utilisateur valide un lot avant de passer au suivant.
- L'utilisateur est enseignant, pas développeur : lui expliquer les choses simplement, en français.

## Règles fixes

- **Rien de personnel dans le code** (nom, lycée, classe, emploi du temps) : tout se saisit dans l'appli.
- **Code et données séparés.** Les données vont dans `~/ProfSuivi-donnees/` (ou le dossier indiqué par `PROFSUIVI_DONNEES`), jamais dans le dépôt. `config.preparer()` refuse un dossier de données placé dans le code.
- **Interface en français**, avec tutoiement (comme dans la maquette).
- **Fonctionne hors connexion** : aucun CDN. Les polices et htmx sont servis depuis `static/`.
- **Vocabulaire paramétrable** (bloc, activité, dossier, groupes, semaines A/B) : ne pas écrire « P1 / P2 » en dur.
- Toute action qui modifie des données passe par une requête POST, protégée par `securite.py` (hôte et origine vérifiés).
- Tant que l'assistant de démarrage n'est pas terminé, les écrans du menu renvoient vers `/demarrage` (dépendance `exiger_demarrage`). Paramètres et `/charte` restent accessibles.
- Après une action, rediriger avec `?ok=<code>` : le message correspondant (dictionnaire `MESSAGES` de `web.py`) s'affiche en haut de la page.
- Champs simples d'une fiche : enregistrement automatique avec HTMX (`hx-trigger="change, input delay:800ms, submit"`), la réponse met à jour l'état « Enregistré » et, via `hx-swap-oob`, les parties de la page qui en dépendent. Le formulaire garde `action`/`method` pour fonctionner sans JavaScript.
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

## Commandes

- Lancer : `uv run python -m profsuivi` (options : `--port`, `--donnees`, `--sans-navigateur`).
- Tests : `uv run pytest`. Ils utilisent toujours un dossier de données temporaire.
