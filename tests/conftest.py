from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from profsuivi.app import creer_application
from profsuivi.config import VARIABLE_DOSSIER
from profsuivi.services import etablissements
from profsuivi.services.annee import annee_active, enregistrer_profil, terminer_demarrage


@pytest.fixture(autouse=True)
def proteger_les_vraies_donnees(tmp_path, monkeypatch):
    """Aucun test ne doit toucher au vrai dossier ~/ProfSuivi-donnees."""
    monkeypatch.setenv(VARIABLE_DOSSIER, str(tmp_path / "donnees-par-defaut"))


def configurer(app) -> None:
    """Fait l'assistant de démarrage avec des données d'exemple (aucune donnée réelle)."""
    with Session(app.state.moteur) as session:
        enregistrer_profil(session, "Camille Exemple", "Économie-gestion", "2026-2027")
        annee = annee_active(session)
        lycee = etablissements.ajouter(session, annee, "Lycée Exemple", "Exempleville")
        etablissements.ajouter_classe(session, lycee, "1re A", "G1, G2", "B12")
        terminer_demarrage(session)


@pytest.fixture
def dossier_donnees(tmp_path) -> Path:
    return tmp_path / "donnees"


@pytest.fixture
def app_vierge(dossier_donnees):
    """Application au premier lancement : l'assistant de démarrage n'est pas fait."""
    return creer_application(dossier_donnees)


@pytest.fixture
def app(app_vierge):
    """Application configurée (assistant terminé)."""
    configurer(app_vierge)
    return app_vierge


@pytest.fixture
def client(app):
    with TestClient(app, base_url="http://localhost") as client:
        yield client


@pytest.fixture
def client_vierge(app_vierge):
    with TestClient(app_vierge, base_url="http://localhost") as client:
        yield client


@pytest.fixture
def session(app):
    with Session(app.state.moteur) as session:
        yield session
