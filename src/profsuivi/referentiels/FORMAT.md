# Format des référentiels ProfSuivi

Un référentiel est un fichier JSON (encodage UTF-8) qui décrit un diplôme : **blocs → activités → compétences**. ProfSuivi en fournit (dossier `src/profsuivi/referentiels/`), et chacun peut en importer ou en exporter depuis l'écran *Suivi du référentiel › Gérer les référentiels*. Un collègue peut ainsi partager le sien.

## Exemple minimal

```json
{
  "format": "profsuivi-referentiel",
  "version_format": 1,
  "identifiant": "bts-exemple",
  "nom": "BTS Exemple",
  "blocs": [
    {
      "code": "BC1",
      "intitule": "Intitulé du bloc",
      "activites": [
        {
          "code": "1.1",
          "intitule": "Intitulé de l'activité",
          "competences": [
            {"code": "1.1.1", "intitule": "Intitulé de la compétence"}
          ]
        }
      ]
    }
  ]
}
```

## Champs

| Champ | Obligatoire | Description |
|---|---|---|
| `format` | oui | toujours `"profsuivi-referentiel"` |
| `version_format` | oui | `1` |
| `identifiant` | oui | identifiant court, unique : lettres minuscules, chiffres et tirets (`bac-pro-agora`) |
| `nom` | oui | nom affiché (`Bac Pro AGOrA`) |
| `intitule`, `niveau`, `source` | non | intitulé complet, niveau du diplôme, texte officiel |
| `blocs` | oui | liste d'au moins un bloc |

**Bloc** : `code` (unique, ex. `BC1`), `intitule`, `activites` (au moins une) ; facultatifs : `pole`, `epreuve` (`code`, `intitule`, `forme`, `coefficient`), `savoirs`.

**Activité** : `code` (unique dans le référentiel, ex. `2.1`), `intitule`, `competences` (liste, peut être vide) ; facultatif : `savoirs`.

**Compétence** : `code` (unique dans le référentiel, ex. `2.1.3`), `intitule` ; facultatif : `indicateurs` (indicateurs d'évaluation, en texte).

**Savoirs** : liste d'objets `{"domaine": "Gestion", "contenu": "…"}`.

Le suivi de progression se fait **par activité**, pour chaque groupe d'une classe. Les compétences, savoirs et indicateurs servent à la génération de documents.
