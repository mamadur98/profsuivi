# ProfSuivi

Application de suivi pour les enseignants, qui tourne **sur ton ordinateur** et s'ouvre dans le navigateur.

Elle sert à suivre ta progression dans le référentiel, tes heures de cours (faites et prévues) et ton cahier de textes. Elle range aussi tes séances déjà préparées et, avec une clé API Claude, génère des exercices, des contrôles et des fiches d'activité à partir de tes cours.

> **État actuel : lots 1 à 11.** Les exports PDF (chaque écran, bilan complet avec page de garde et sommaire), la nouvelle année (archivage de l'année en cours, consultable ensuite en lecture seule), les fonctions IA (analyse du texte du titulaire, lecture d'une photo d'emploi du temps, rattachement des cours au référentiel, séance « dans ton style »), le générateur de documents (avec ta clé API Claude), la banque d'entreprises, le tableau de bord, le socle, l'assistant de démarrage, les établissements, le suivi du référentiel (Bac Pro AGOrA fourni), la bibliothèque de cours, l'emploi du temps, le calendrier et le cahier de textes (avec le récapitulatif mensuel en PDF) sont en place. Les autres écrans arrivent lot par lot.

## Ouvrir ProfSuivi

- **macOS** : double-clique sur `lancer.command`.
- **Windows** : double-clique sur `lancer.bat`.

Une fenêtre de terminal s'ouvre, puis le navigateur affiche ProfSuivi à l'adresse <http://localhost:8000>. Laisse la fenêtre du terminal ouverte pendant que tu utilises l'application. Ferme-la pour arrêter ProfSuivi.

Ces lanceurs ont besoin de l'outil [uv](https://docs.astral.sh/uv/). La commande d'installation en une ligne pour les collègues arrivera au lot 12.

## Où sont mes données ?

Dans le dossier **`ProfSuivi-donnees`** de ton dossier personnel (`~/ProfSuivi-donnees` sur Mac, `C:\Users\<toi>\ProfSuivi-donnees` sous Windows). Il est séparé du code : une mise à jour ou une réinstallation de l'application n'y touche jamais.

| Élément | Contenu |
|---|---|
| `profsuivi.db` | la base de données |
| `fichiers/` | les cours importés, les documents générés, les exports PDF |
| `sauvegardes/` | les sauvegardes automatiques (avant une restauration ou une mise à jour) |

L'application ne stocke **aucune donnée personnelle d'élève**.

## Sauvegarder et restaurer

Dans **Paramètres** :

- **Exporter une sauvegarde** télécharge un fichier `.zip` avec la base et le dossier `fichiers/`. Ta clé API n'y est pas incluse.
- **Restaurer** remplace tes données par celles d'une sauvegarde. ProfSuivi garde d'abord une copie automatique de tes données actuelles.

## Pour les développeurs

```bash
uv run python -m profsuivi            # lance l'application (--port, --donnees, --sans-navigateur)
uv run pytest                         # lance les tests
```

Le code est dans `src/profsuivi/`. Les règles de développement sont dans `CLAUDE.md`.
