import sqlite3
from contextlib import closing

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import inspect
from sqlmodel import SQLModel

from profsuivi import db, modeles  # noqa: F401
from profsuivi.app import creer_application
from profsuivi.db import ErreurBase


def test_nouvelle_base_au_dernier_schema(app):
    assert db.revision_courante(app.state.moteur) == db.revision_cible()
    tables = set(inspect(app.state.moteur).get_table_names())
    assert {"annee_scolaire", "reglage", "alembic_version"} <= tables


def test_les_modeles_correspondent_aux_migrations(app):
    """Si ce test échoue : une table a changé dans modeles.py sans migration Alembic."""
    with app.state.moteur.connect() as connexion:
        differences = compare_metadata(MigrationContext.configure(connexion), SQLModel.metadata)
    assert differences == []


def test_cles_etrangeres_activees(app):
    with app.state.moteur.connect() as connexion:
        assert connexion.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1


def test_reouverture_sans_sauvegarde_ni_migration(dossier_donnees):
    creer_application(dossier_donnees).state.moteur.dispose()
    creer_application(dossier_donnees).state.moteur.dispose()
    assert list((dossier_donnees / "sauvegardes").iterdir()) == []


def test_sauvegarde_automatique_avant_mise_a_jour_du_schema(dossier_donnees, monkeypatch):
    creer_application(dossier_donnees).state.moteur.dispose()
    # Simule une nouvelle version du code qui attend un schéma plus récent.
    monkeypatch.setattr(db, "revision_cible", lambda: "nouvelle")
    creer_application(dossier_donnees).state.moteur.dispose()
    automatiques = list((dossier_donnees / "sauvegardes").glob("*avant-mise-a-jour*.zip"))
    assert len(automatiques) == 1


def test_base_d_une_version_plus_recente_refusee(dossier_donnees):
    creer_application(dossier_donnees).state.moteur.dispose()
    with closing(sqlite3.connect(dossier_donnees / "profsuivi.db")) as connexion:
        connexion.execute("UPDATE alembic_version SET version_num = '9999'")
        connexion.commit()
    with pytest.raises(ErreurBase, match="plus récente"):
        creer_application(dossier_donnees)


def test_fichier_de_base_illisible(dossier_donnees):
    dossier_donnees.mkdir()
    (dossier_donnees / "profsuivi.db").write_text("ceci n'est pas une base de données " * 20)
    with pytest.raises(ErreurBase, match="lisible"):
        creer_application(dossier_donnees)


def test_mise_a_jour_d_une_base_existante_sans_perte(dossier_donnees):
    """Une migration qui recrée la table classe ne doit pas effacer les groupes en cascade."""
    from profsuivi.config import preparer

    emplacements = preparer(dossier_donnees)
    moteur = db.creer_moteur(emplacements.base)
    db.mettre_a_jour_schema(moteur, "0002")
    with moteur.begin() as connexion:
        connexion.exec_driver_sql("INSERT INTO annee_scolaire (id, libelle, active, archivee) VALUES (1, '2026-2027', 1, 0)")
        connexion.exec_driver_sql("INSERT INTO etablissement (id, annee_id, nom, ville, fin_inconnue, infos_pratiques) VALUES (1, 1, 'Lycée', '', 0, '')")
        connexion.exec_driver_sql("INSERT INTO classe (id, etablissement_id, nom, salles) VALUES (1, 1, '1re A', '')")
        connexion.exec_driver_sql("INSERT INTO groupe (id, classe_id, nom, ordre) VALUES (1, 1, 'G1', 0), (2, 1, 'G2', 1)")
    moteur.dispose()

    app = creer_application(dossier_donnees)
    with app.state.moteur.connect() as connexion:
        assert connexion.exec_driver_sql("SELECT count(*) FROM groupe").scalar() == 2
        assert connexion.exec_driver_sql("SELECT notes_titulaire FROM classe").scalar() == ""
    assert db.revision_courante(app.state.moteur) == db.revision_cible()
    assert len(list((dossier_donnees / "sauvegardes").glob("*avant-mise-a-jour*.zip"))) == 1
