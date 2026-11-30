from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from profsuivi.app import creer_application
from profsuivi.config import VARIABLE_DOSSIER


@pytest.fixture(autouse=True)
def proteger_les_vraies_donnees(tmp_path, monkeypatch):
    """Aucun test ne doit toucher au vrai dossier ~/ProfSuivi-donnees."""
    monkeypatch.setenv(VARIABLE_DOSSIER, str(tmp_path / "donnees-par-defaut"))


@pytest.fixture
def dossier_donnees(tmp_path) -> Path:
    return tmp_path / "donnees"


@pytest.fixture
def app(dossier_donnees):
    return creer_application(dossier_donnees)


@pytest.fixture
def client(app):
    with TestClient(app, base_url="http://localhost") as client:
        yield client
