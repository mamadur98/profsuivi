# ProfSuivi

Une application de suivi pour les enseignants, qui tourne **sur ton ordinateur** et s'ouvre dans ton navigateur.

Elle t'aide à :

- **suivre ta progression** dans le référentiel de ton diplôme (Bac Pro AGOrA fourni, d'autres importables), en distinguant ce qu'a fait le professeur titulaire et ce que tu as fait toi-même, groupe par groupe ;
- **compter tes heures** de cours, faites et prévues, en tenant compte des vacances, des jours fériés et des stages (PFMP) ;
- **tenir ton cahier de textes** : chaque séance passée de ton emploi du temps est à pointer, « faite » ou « annulée » avec son motif ;
- **ranger tes cours** (Word, PDF, PowerPoint) par activité et par dossier, et décrire ta méthodologie ;
- **générer avec l'IA** des exercices, fiches d'activité, contrôles et sujets type examen à partir de tes cours, avec une entreprise réelle ou fictive (Claude ou un autre service d'IA, avec ton propre compte) ;
- **exporter en PDF** chaque écran, un récapitulatif mensuel de tes heures, ou un bilan complet (par exemple pour la passation au titulaire) ;
- **repartir de zéro** chaque année, sans perdre tes cours.

ProfSuivi ne stocke **aucune donnée personnelle d'élève** (pas de noms, pas de notes, pas d'absences).

> 📄 **Mode d'emploi en PDF** (4 pages, à imprimer ou à envoyer) : [ProfSuivi_mode_emploi.pdf](https://github.com/mamadur98/profsuivi/raw/main/docs/ProfSuivi_mode_emploi.pdf)

---

## Installer ProfSuivi

Il suffit de **copier une ligne** dans un terminal. Elle installe tout ce qu'il faut, sans droits administrateur.

### Sur Mac (ou Linux)

1. Ouvre l'application **Terminal** (Applications › Utilitaires › Terminal).
2. Copie cette ligne, colle-la, puis appuie sur Entrée :

```bash
curl -fsSL https://raw.githubusercontent.com/mamadur98/profsuivi/main/install.sh | bash
```

### Sur Windows

1. Ouvre **PowerShell** (menu Démarrer, tape « PowerShell »).
2. Copie cette ligne, colle-la, puis appuie sur Entrée :

```powershell
irm https://raw.githubusercontent.com/mamadur98/profsuivi/main/install.ps1 | iex
```

### Ce que fait la commande

Elle affiche chaque étape en français :

1. elle vérifie ton ordinateur et installe **uv**, l'outil qui installe lui-même la bonne version de Python ;
2. elle télécharge la dernière version de ProfSuivi dans le dossier `ProfSuivi` de ton dossier personnel ;
3. elle installe les composants nécessaires (une minute environ) ;
4. elle crée ton dossier de données `ProfSuivi-donnees` (s'il existe déjà, elle n'y touche pas) ;
5. elle crée un raccourci **ProfSuivi** sur ton bureau (et dans le menu Démarrer sous Windows) ;
6. elle ouvre ProfSuivi dans ton navigateur, sur l'assistant de démarrage.

Tu peux relancer la même commande sans risque : elle **met à jour** ProfSuivi, sans toucher à tes données.

> **Sécurité.** Cette commande exécute un script téléchargé sur Internet. Ne l'utilise qu'avec l'adresse du dépôt officiel de ProfSuivi : <https://github.com/mamadur98/profsuivi>. Si tu préfères ne pas exécuter de script téléchargé, suis l'installation manuelle plus bas.

## Ouvrir ProfSuivi

Double-clique sur le raccourci **ProfSuivi** de ton bureau. Une fenêtre de terminal s'ouvre, puis ton navigateur affiche ProfSuivi à l'adresse <http://localhost:8000>.

Laisse la fenêtre du terminal ouverte pendant que tu utilises ProfSuivi. Ferme-la pour l'arrêter.

ProfSuivi fonctionne **sans Internet**, sauf les fonctions IA et l'import du calendrier scolaire officiel.

## L'IA (pour les fonctions IA)

Les fonctions IA (générateur de documents, analyse du texte du titulaire, lecture d'une photo d'emploi du temps, séance « dans ton style », découpage d'un référentiel PDF) utilisent une IA avec **ton propre compte**. Sans IA configurée, ProfSuivi marche quand même : ces boutons sont simplement grisés.

Tout se règle dans **Paramètres › Intelligence artificielle**. Deux possibilités :

**Claude, d'Anthropic (recommandé)** : les consignes de ProfSuivi ont été réglées pour lui.

1. crée un compte sur la console d'Anthropic : <https://console.anthropic.com> ;
2. ajoute un peu de crédit (paiement à l'usage : quelques euros suffisent pour commencer) ;
3. dans « API Keys », crée une clé, copie-la ;
4. colle-la dans Paramètres, choix « Claude », puis clique sur « Tester ».

**Un autre service** : tout service « compatible OpenAI » convient, par exemple Mistral (entreprise française), OpenAI (ChatGPT), Google Gemini, OpenRouter, ou une IA installée sur ton ordinateur avec [Ollama](https://ollama.com) (gratuite, sans clé, mais il faut un ordinateur assez puissant). Choisis « Autre service », le service (son adresse se remplit toute seule), écris le **nom du modèle** (indiqué dans la documentation du service), colle ta clé, puis clique sur « Tester ». Avec un autre modèle que Claude, les résultats peuvent être de qualité différente ; pour lire une photo, le modèle doit accepter les images.

**Combien ça coûte ?** Tu paies le service d'IA à l'usage, selon la longueur de tes cours et des documents générés. Avec Claude, un document coûte en général de quelques centimes à quelques dizaines de centimes d'euro ; un usage régulier revient à quelques euros par mois. Tu peux fixer une limite de dépense dans la console du service.

Tes réglages et ta clé restent sur ton ordinateur, dans le fichier `.env` de ton dossier de données. Ils ne sont jamais inclus dans les sauvegardes.

## Où sont mes données ?

Dans le dossier **`ProfSuivi-donnees`** de ton dossier personnel (`~/ProfSuivi-donnees` sur Mac, `C:\Users\<toi>\ProfSuivi-donnees` sous Windows). Il est séparé de l'application : une mise à jour ou une réinstallation n'y touche jamais.

| Élément | Contenu |
|---|---|
| `profsuivi.db` | la base de données |
| `fichiers/cours/` | les cours importés dans la bibliothèque |
| `fichiers/generes/` | les documents générés exportés en Word et PDF |
| `fichiers/exports/` | les PDF exportés (récapitulatifs, bilans, écrans) |
| `sauvegardes/` | les sauvegardes automatiques |
| `.env` | les réglages de l'IA (service, modèle, clé) |

## Sauvegarder et restaurer

Dans **Paramètres** :

- **Exporter une sauvegarde** télécharge un fichier `.zip` avec toutes tes données (sauf ta clé API). Range-le sur une clé USB ou dans ton espace en ligne.
- **Restaurer** remplace tes données par celles d'une sauvegarde. ProfSuivi garde d'abord une copie automatique de tes données actuelles.

ProfSuivi fait aussi une sauvegarde automatique avant chaque mise à jour, chaque restauration et chaque passage à une nouvelle année.

## Mettre à jour

Au choix :

- dans **Paramètres › Version et mises à jour**, clique sur « Vérifier les mises à jour », puis sur « Installer » si une nouvelle version existe. Ferme ensuite ProfSuivi et relance-le ;
- ou relance la commande d'installation ;
- ou, dans un terminal, dans le dossier `ProfSuivi` : `uv run profsuivi update`.

Une sauvegarde de tes données est toujours faite avant, et la base est mise à jour automatiquement au démarrage suivant.

## Une nouvelle année

Le bouton **« Démarrer une nouvelle année »**, en bas du menu, archive l'année en cours (tu peux toujours la consulter, en lecture seule, depuis Paramètres) et repart de zéro pour le suivi, les heures, le cahier de textes, le calendrier et l'emploi du temps. Tu choisis ce que tu gardes : bibliothèque de cours, documents générés, référentiel, entreprises, méthodologie.

## Désinstaller

- **Mac / Linux** : dans un terminal, `bash ~/ProfSuivi/uninstall.sh`
- **Windows** : dans PowerShell, `powershell -ExecutionPolicy ByPass -File "$HOME\ProfSuivi\uninstall.ps1"`

Le script supprime l'application et ses raccourcis. Il te **demande** avant de supprimer tes données, et propose d'en faire une copie sur ton bureau d'abord.

## Installation manuelle

Si tu préfères ne pas exécuter le script d'installation :

1. installe **uv** en suivant <https://docs.astral.sh/uv/getting-started/installation/> ;
2. télécharge la dernière version de ProfSuivi sur <https://github.com/mamadur98/profsuivi/releases> (fichier « Source code (zip) ») et décompresse-la où tu veux ;
3. dans ce dossier, double-clique sur `lancer.command` (Mac) ou `lancer.bat` (Windows). La première ouverture installe les composants.

## Confidentialité

Chaque installation est indépendante : pas de compte, pas de serveur central, pas de statistiques d'utilisation. Rien n'est envoyé ailleurs que vers le service d'IA que tu as choisi, et seulement quand tu utilises une fonction IA (le texte de tes cours, ta demande, ton référentiel ; jamais de nom d'élève). L'import du calendrier officiel n'envoie que l'année et la zone de vacances.

## Partager un référentiel avec un collègue

Dans **Suivi du référentiel › Gérer les référentiels** : « Exporter » produit un fichier `.json` que ton collègue importe de son côté. Tu peux aussi importer le PDF du référentiel officiel : l'IA le découpe en blocs, activités et compétences, et tu relis avant d'installer. Le format est décrit dans `src/profsuivi/referentiels/FORMAT.md`.

---

## Pour les développeurs

```bash
uv run python -m profsuivi            # lance l'application (--port, --donnees, --sans-navigateur)
uv run pytest                         # lance les tests
uv run profsuivi version              # affiche la version
```

Le code est dans `src/profsuivi/` (FastAPI, gabarits Jinja2 + HTMX, SQLite avec SQLModel et Alembic). Les règles de développement sont dans `CLAUDE.md`, l'état du projet dans `docs/AVANCEMENT.md`.

Pour publier une version : mettre à jour `__version__` dans `src/profsuivi/__init__.py`, puis créer une *release* GitHub `vX.Y.Z` (`gh release create vX.Y.Z`). Les copies installées la proposent dans Paramètres › Version et mises à jour.
