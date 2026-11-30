"""Environnement Alembic de ProfSuivi.

Utilisé de deux façons :
- par l'application au démarrage (profsuivi.db.mettre_a_jour_schema), qui fournit
  la connexion ;
- en développement, par la commande `alembic` (voir alembic.ini) : la base utilisée
  est celle du dossier de données. Définir PROFSUIVI_DONNEES pour ne pas toucher
  à ses vraies données.
"""

from alembic import context
from sqlmodel import SQLModel

from profsuivi import config as config_profsuivi
from profsuivi import modeles  # noqa: F401  (déclare les tables)
from profsuivi.db import creer_moteur


def _executer(connexion) -> None:
    context.configure(
        connection=connexion,
        target_metadata=SQLModel.metadata,
        render_as_batch=True,  # SQLite ne sait pas modifier une colonne sans recréer la table
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Le mode hors ligne d'Alembic n'est pas utilisé par ProfSuivi.")

connexion_fournie = context.config.attributes.get("connection")
if connexion_fournie is not None:
    _executer(connexion_fournie)
else:
    moteur = creer_moteur(config_profsuivi.preparer().base)
    with moteur.begin() as connexion:
        _executer(connexion)
    moteur.dispose()
