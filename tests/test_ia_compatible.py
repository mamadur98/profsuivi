"""Services d'IA « compatibles OpenAI » (Mistral, OpenAI, Gemini, OpenRouter, Ollama…) : réglages,
format des demandes, repli sans format JSON imposé, erreurs. Aucun vrai appel : le service est simulé."""

import json
import stat

import pytest

from profsuivi.services import ia

SCHEMA = {"type": "object", "properties": {"secteur": {"type": "string"}}, "required": ["secteur"], "additionalProperties": False}


def reponse(texte: str, finish_reason: str = "stop") -> dict:
    return {"model": "modele-essai", "choices": [{"message": {"role": "assistant", "content": texte}, "finish_reason": finish_reason}]}


@pytest.fixture
def emplacements(app):
    return app.state.emplacements


@pytest.fixture
def service(emplacements, monkeypatch):
    """Un service compatible réglé ; les requêtes sont gardées et la réponse est préparée."""
    ia.enregistrer_compatible(emplacements, "https://api.exemple.test/v1/", "modele-essai", "cle-secrete-123")
    etat = type("Etat", (), {"requetes": [], "reponses": [reponse(json.dumps({"secteur": "Commerce"}))]})()

    def requete(reglages, chemin, corps=None, delai=600.0):
        etat.requetes.append((reglages, chemin, corps))
        suivante = etat.reponses.pop(0)
        if isinstance(suivante, Exception):
            raise suivante
        return suivante

    monkeypatch.setattr(ia, "_requete", requete)
    return etat


def test_reglages_enregistres(emplacements):
    ia.enregistrer_compatible(emplacements, " https://api.mistral.ai/v1/ ", "mistral-large-latest", "cle-123")
    reglages = ia.lire_reglages(emplacements)
    assert (reglages.fournisseur, reglages.url, reglages.modele, reglages.cle) == ("compatible", "https://api.mistral.ai/v1", "mistral-large-latest", "cle-123")
    assert ia.disponible(emplacements) and stat.S_IMODE(emplacements.secrets.stat().st_mode) == 0o600
    ia.enregistrer_compatible(emplacements, "https://api.mistral.ai/v1", "mistral-small-latest")  # clé vide : gardée
    assert ia.lire_reglages(emplacements).cle == "cle-123"
    ia.enregistrer_cle(emplacements, "sk-ant-essai-1234567890")  # retour à Claude
    assert ia.lire_reglages(emplacements).fournisseur == "anthropic"
    ia.supprimer_cle(emplacements)
    assert not ia.disponible(emplacements)


def test_ollama_sans_cle(emplacements):
    ia.enregistrer_compatible(emplacements, "http://localhost:11434/v1", "llama3.2-vision")
    assert ia.disponible(emplacements) and ia.lire_reglages(emplacements).cle == ""


@pytest.mark.parametrize(
    ("url", "modele", "message"),
    [("", "m", "adresse"), ("pas une adresse", "m", "adresse"), ("http://api.exemple.com/v1", "m", "https://"), ("https://api.exemple.com/v1", "", "nom du modèle")],
)
def test_reglages_invalides(emplacements, url, modele, message):
    with pytest.raises(ia.ErreurIA, match=message):
        ia.enregistrer_compatible(emplacements, url, modele, "cle")


def test_demande_au_format_openai(emplacements, service):
    image = ia.bloc_image(b"\x89PNG" + b"0" * 10, "photo.png")
    resultat = ia.appeler(emplacements, "completer_entreprise", [image, {"type": "text", "text": "Entreprise : Exemple"}], SCHEMA)
    assert resultat.donnees == {"secteur": "Commerce"} and resultat.modele == "modele-essai"
    reglages, chemin, corps = service.requetes[0]
    assert chemin == "/chat/completions" and reglages.url == "https://api.exemple.test/v1" and reglages.cle == "cle-secrete-123"
    assert corps["model"] == "modele-essai"
    assert corps["messages"][0] == {"role": "system", "content": ia.consigne("completer_entreprise")}
    assert corps["messages"][1]["content"][0]["image_url"]["url"].startswith("data:image/png;base64,")
    assert corps["messages"][1]["content"][1] == {"type": "text", "text": "Entreprise : Exemple"}
    assert corps["response_format"]["json_schema"]["schema"] == SCHEMA


def test_repli_si_le_format_json_n_est_pas_accepte(emplacements, service):
    service.reponses = [ia.ErreurHTTP(400, "response_format non pris en charge"), reponse('Voici :\n```json\n{"secteur": "Banque"}\n```')]
    assert ia.appeler(emplacements, "completer_entreprise", "x", SCHEMA).donnees == {"secteur": "Banque"}
    second = service.requetes[1][2]
    assert "response_format" not in second and "schéma JSON" in second["messages"][0]["content"]


@pytest.mark.parametrize(
    ("reponse_service", "message"),
    [
        (ia.ErreurHTTP(401), "clé API n'est pas acceptée"),
        (ia.ErreurHTTP(404), "modèle introuvable"),
        (ia.ErreurHTTP(429), "Trop de demandes"),
        (ia.ErreurHTTP(503), "indisponible"),
        (OSError("refusé"), "injoignable"),
        (reponse("{", "length"), "trop longue"),
        ({"pas": "de choix"}, "inattendue"),
        (reponse("pas du JSON"), "illisible"),
    ],
)
def test_erreurs_en_francais(emplacements, service, reponse_service, message):
    service.reponses = [reponse_service]
    with pytest.raises(ia.ErreurIA, match=message):
        ia.appeler(emplacements, "completer_entreprise", "x", SCHEMA)


def test_tester_le_service(emplacements, service):
    service.reponses = [{"data": [{"id": "modele-essai"}, {"id": "autre"}]}]
    assert "modele-essai" in ia.tester(emplacements)
    service.reponses = [{"data": [{"id": "autre"}]}]
    with pytest.raises(ia.ErreurIA, match="ne propose pas le modèle"):
        ia.tester(emplacements)
    service.reponses = [ia.ErreurHTTP(404), reponse("OK")]  # pas de liste des modèles : petite demande
    assert "modele-essai" in ia.tester(emplacements)


def test_ecran_parametres_et_generation(client, app, service):
    ia.supprimer_cle(app.state.emplacements)
    page = client.get("/parametres").text
    assert "Autre service" in page and "Mistral (France)" in page and 'data-adresse="https://api.mistral.ai/v1"' in page
    reponse_ecran = client.post("/parametres/ia", data={"url": "https://api.mistral.ai/v1", "modele": "mistral-large-latest", "cle": "cle-mistral-123"}, follow_redirects=False)
    assert reponse_ecran.status_code == 303
    page = client.get("/parametres").text
    assert "https://api.mistral.ai/v1" in page and "mistral-large-latest" in page and "cle-mistral-123" not in page
    assert client.post("/parametres/ia", data={"url": "", "modele": "x"}).status_code == 400
    assert "IA à configurer" not in client.get("/generateur").text  # les fonctions IA sont actives
    service.reponses = [{"data": [{"id": "mistral-large-latest"}]}]
    assert "L&#39;IA fonctionne" in client.post("/parametres/cle/tester").text
