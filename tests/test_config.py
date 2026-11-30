import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from profsuivi import config
from profsuivi.app import creer_application
from profsuivi.config import DossierDonneesInvalide


def test_dossier_par_defaut_dans_le_dossier_personnel(monkeypatch):
    monkeypatch.delenv(config.VARIABLE_DOSSIER, raising=False)
    assert config.dossier_donnees_par_defaut() == Path.home() / "ProfSuivi-donnees"


def test_variable_d_environnement(monkeypatch, tmp_path):
    monkeypatch.setenv(config.VARIABLE_DOSSIER, str(tmp_path / "ailleurs"))
    assert config.dossier_donnees_par_defaut() == tmp_path / "ailleurs"


def test_preparer_cree_les_sous_dossiers(dossier_donnees):
    emplacements = config.preparer(dossier_donnees)
    for chemin in (
        emplacements.fichiers / "cours",
        emplacements.fichiers / "generes",
        emplacements.fichiers / "exports",
        emplacements.sauvegardes,
        emplacements.temporaire,
    ):
        assert chemin.is_dir()


def test_preparer_garde_un_dossier_existant(dossier_donnees):
    emplacements = config.preparer(dossier_donnees)
    (emplacements.fichiers / "cours" / "mon-cours.docx").write_bytes(b"cours")
    config.preparer(dossier_donnees)
    assert (emplacements.fichiers / "cours" / "mon-cours.docx").read_bytes() == b"cours"


def test_refuse_un_dossier_de_donnees_dans_le_code():
    with pytest.raises(DossierDonneesInvalide, match="dossier du code"):
        config.preparer(config.racine_du_code() / "donnees")


def test_refuse_un_fichier_a_la_place_du_dossier(tmp_path):
    fichier = tmp_path / "pas-un-dossier"
    fichier.write_text("x")
    with pytest.raises(DossierDonneesInvalide, match="pas un dossier"):
        config.preparer(fichier)


def _inventaire(racine: Path) -> set[str]:
    ignores = {".venv", ".git", "__pycache__", ".pytest_cache", ".claude", "prive"}
    trouves = set()
    for dossier, sous_dossiers, fichiers in os.walk(racine):
        sous_dossiers[:] = [d for d in sous_dossiers if d not in ignores]
        for nom in fichiers:
            trouves.add(str(Path(dossier, nom).relative_to(racine)))
    return trouves


def test_rien_n_est_ecrit_dans_le_dossier_du_code(dossier_donnees):
    code = config.racine_du_code()
    avant = _inventaire(code)
    app = creer_application(dossier_donnees)
    with TestClient(app, base_url="http://localhost") as client:
        for chemin in ("/", "/parametres", "/charte"):
            assert client.get(chemin).status_code == 200
        sauvegarde = client.post("/parametres/sauvegarde").content
        reponse = client.post(
            "/parametres/restaurer",
            files={"fichier": ("s.zip", sauvegarde, "application/zip")},
            data={"confirmation": "1"},
            follow_redirects=False,
        )
        assert reponse.status_code == 303
    assert _inventaire(code) == avant
    assert (dossier_donnees / "profsuivi.db").is_file()
