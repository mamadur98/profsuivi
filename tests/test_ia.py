"""Lot 8 : module IA (clé, appels, erreurs). Aucun vrai appel : l'API est simulée."""

import json
import stat
import zipfile
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from profsuivi.services import ia
from profsuivi.services.sauvegarde import creer_sauvegarde_export


def fausse_reponse(texte: str, stop_reason: str = "end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=texte)], model=ia.MODELE)


@pytest.fixture
def emplacements(app):
    return app.state.emplacements


def test_cle_enregistree_dans_le_dossier_de_donnees(emplacements):
    assert ia.lire_cle(emplacements) == "" and not ia.disponible(emplacements)
    ia.enregistrer_cle(emplacements, "  sk-ant-api03-abcdefghijklmnop  ")
    assert ia.lire_cle(emplacements) == "sk-ant-api03-abcdefghijklmnop"
    assert emplacements.secrets.parent == emplacements.racine
    assert stat.S_IMODE(emplacements.secrets.stat().st_mode) == 0o600
    assert ia.cle_masquee(ia.lire_cle(emplacements)) == "sk-ant-…mnop"
    ia.supprimer_cle(emplacements)
    assert not ia.disponible(emplacements)


@pytest.mark.parametrize("cle", ["", "   ", "sk-ant avec espace"])
def test_cle_invalide_refusee(emplacements, cle):
    with pytest.raises(ia.ErreurIA):
        ia.enregistrer_cle(emplacements, cle)


def test_la_cle_n_est_jamais_dans_une_sauvegarde(emplacements):
    ia.enregistrer_cle(emplacements, "sk-ant-secret-1234567890")
    archive = creer_sauvegarde_export(emplacements)
    with zipfile.ZipFile(archive) as zip_:
        assert not any(".env" in nom for nom in zip_.namelist())
        assert all(b"sk-ant-secret" not in zip_.read(nom) for nom in zip_.namelist() if not nom.endswith(".db"))


def test_sans_cle_pas_d_appel(emplacements, monkeypatch):
    monkeypatch.setattr(ia, "_executer", lambda cle, parametres: pytest.fail("aucun appel attendu"))
    with pytest.raises(ia.SansCle):
        ia.appeler(emplacements, "completer_entreprise", "Entreprise : Exemple")


def test_parametres_envoyes(emplacements, monkeypatch):
    ia.enregistrer_cle(emplacements, "sk-ant-test-1234567890")
    envoyes = {}

    def executer(cle, parametres):
        envoyes.update(parametres, cle=cle)
        return fausse_reponse(json.dumps({"ok": "oui"}))

    monkeypatch.setattr(ia, "_executer", executer)
    reponse = ia.appeler(emplacements, "completer_entreprise", "Entreprise : Exemple", {"type": "object"}, effort="low", max_tokens=4000)
    assert reponse.donnees == {"ok": "oui"}
    assert envoyes["cle"] == "sk-ant-test-1234567890"
    assert envoyes["model"] == "claude-opus-5-5" and envoyes["max_tokens"] == 4000
    assert envoyes["output_config"] == {"effort": "low", "format": {"type": "json_schema", "schema": {"type": "object"}}}
    assert envoyes["fallbacks"] == "default" and envoyes["betas"] == ["server-side-fallback-2026-07-01"]
    assert envoyes["system"].startswith("Tu aides un professeur")
    assert "thinking" not in envoyes  # adaptatif par défaut sur ce modèle


@pytest.mark.parametrize(
    ("reponse", "message"),
    [
        (fausse_reponse("", "refusal"), "refusé"),
        (fausse_reponse("{\"a\"", "max_tokens"), "trop longue"),
        (fausse_reponse("pas du JSON"), "illisible"),
    ],
)
def test_reponses_inexploitables(emplacements, monkeypatch, reponse, message):
    ia.enregistrer_cle(emplacements, "sk-ant-test-1234567890")
    monkeypatch.setattr(ia, "_executer", lambda cle, parametres: reponse)
    with pytest.raises(ia.ErreurIA, match=message):
        ia.appeler(emplacements, "completer_entreprise", "x", {"type": "object"})


def _requete():
    return httpx2.Request("POST", "https://api.anthropic.com/v1/messages")


@pytest.mark.parametrize(
    ("erreur", "message"),
    [
        (anthropic.APIConnectionError(request=_requete()), "Pas de connexion Internet"),
        (anthropic.AuthenticationError("non", response=httpx2.Response(401, request=_requete()), body=None), "pas acceptée"),
        (anthropic.RateLimitError("trop", response=httpx2.Response(429, request=_requete()), body=None), "Trop de demandes"),
        (anthropic.InternalServerError("panne", response=httpx2.Response(529, request=_requete()), body=None), "surchargé"),
    ],
)
def test_erreurs_traduites_en_francais(emplacements, monkeypatch, erreur, message):
    ia.enregistrer_cle(emplacements, "sk-ant-test-1234567890")

    def echec(cle, parametres):
        raise erreur

    monkeypatch.setattr(ia, "_executer", echec)
    with pytest.raises(ia.ErreurIA, match=message):
        ia.appeler(emplacements, "completer_entreprise", "x")


def test_toutes_les_consignes_existent():
    for nom in ("generer_document", "completer_entreprise", "inventer_entreprise"):
        assert len(ia.consigne(nom)) > 200
