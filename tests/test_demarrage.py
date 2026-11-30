import html
import re

import pytest
from sqlmodel import Session

from profsuivi.navigation import ECRANS
from profsuivi.services.annee import demarrage_termine


def _suivre(client, chemin, **donnees):
    return client.post(chemin, data=donnees, follow_redirects=False)


@pytest.mark.parametrize("chemin", [e.chemin for e in ECRANS] + ["/etablissements/1"])
def test_premier_lancement_renvoie_vers_l_assistant(client_vierge, chemin):
    reponse = client_vierge.get(chemin, follow_redirects=False)
    assert reponse.status_code == 303
    assert reponse.headers["location"] == "/demarrage"


def test_parametres_et_charte_accessibles_avant_l_assistant(client_vierge):
    assert client_vierge.get("/parametres").status_code == 200
    assert client_vierge.get("/charte").status_code == 200


def test_assistant_complet(client_vierge, app_vierge):
    client = client_vierge
    assert client.get("/demarrage", follow_redirects=False).headers["location"] == "/demarrage/profil"
    page = client.get("/demarrage/profil").text
    assert 'aria-current="step"' in page
    assert re.search(r'name="annee" value="\d{4}-\d{4}"', page)

    reponse = _suivre(client, "/demarrage/profil", nom="Camille Exemple", matiere="Économie-gestion", annee="2026-2027")
    assert reponse.headers["location"] == "/demarrage/etablissements"

    reponse = _suivre(client, "/demarrage/etablissements", nom="Lycée Exemple", ville="Exempleville", action="ajouter")
    assert reponse.headers["location"] == "/demarrage/etablissements"
    assert "Lycée Exemple" in client.get("/demarrage/etablissements").text

    reponse = _suivre(client, "/demarrage/etablissements", nom="", action="suivant")
    assert reponse.headers["location"] == "/demarrage/classes"

    identifiant = re.search(r'name="etablissement_id" value="(\d+)"', client.get("/demarrage/classes").text)[1]
    reponse = _suivre(client, "/demarrage/classes", nom="1re A", groupes="G1, G2", etablissement_id=identifiant, action="suivant")
    assert reponse.headers["location"] == "/demarrage/referentiel"

    recap = client.get("/demarrage/referentiel").text
    assert "Camille Exemple · Économie-gestion" in recap
    assert "1re A" in recap

    reponse = _suivre(client, "/demarrage/terminer")
    assert reponse.headers["location"] == "/?ok=demarrage_termine"
    accueil = html.unescape(client.get("/?ok=demarrage_termine").text)
    assert "C'est prêt" in accueil
    assert "Bonjour Camille Exemple" in accueil
    with Session(app_vierge.state.moteur) as session:
        assert demarrage_termine(session)

    # Une fois terminé, l'assistant ne se rouvre plus.
    assert client.get("/demarrage/profil", follow_redirects=False).headers["location"] == "/"


def test_profil_incorrect_garde_la_saisie(client_vierge):
    reponse = client_vierge.post("/demarrage/profil", data={"nom": "Camille", "matiere": "", "annee": "2026"})
    assert reponse.status_code == 400
    assert "Indique ta matière." in reponse.text
    assert "sous la forme 2026-2027" in reponse.text
    assert 'value="Camille"' in reponse.text


def test_on_ne_peut_pas_sauter_d_etape(client_vierge):
    for etape in ("etablissements", "classes", "referentiel"):
        reponse = client_vierge.get(f"/demarrage/{etape}", follow_redirects=False)
        assert reponse.headers["location"] == "/demarrage/profil"
    assert _suivre(client_vierge, "/demarrage/terminer").headers["location"] == "/demarrage/profil"


def test_suivant_ajoute_l_etablissement_tape_sans_cliquer_sur_ajouter(client_vierge):
    _suivre(client_vierge, "/demarrage/profil", nom="Camille", matiere="Éco", annee="2026-2027")
    reponse = _suivre(client_vierge, "/demarrage/etablissements", nom="Lycée Oublié", action="suivant")
    assert reponse.headers["location"] == "/demarrage/classes"
    assert "Lycée Oublié" in client_vierge.get("/demarrage/classes").text


def test_suivant_sans_etablissement_refuse(client_vierge):
    _suivre(client_vierge, "/demarrage/profil", nom="Camille", matiere="Éco", annee="2026-2027")
    reponse = client_vierge.post("/demarrage/etablissements", data={"nom": "", "action": "suivant"})
    assert reponse.status_code == 400
    assert "au moins un établissement" in reponse.text


def test_retirer_un_etablissement(client_vierge):
    _suivre(client_vierge, "/demarrage/profil", nom="Camille", matiere="Éco", annee="2026-2027")
    _suivre(client_vierge, "/demarrage/etablissements", nom="Lycée À Retirer", action="ajouter")
    page = client_vierge.get("/demarrage/etablissements").text
    identifiant = re.search(r"/demarrage/etablissements/(\d+)/retirer", page)[1]
    _suivre(client_vierge, f"/demarrage/etablissements/{identifiant}/retirer")
    assert "Lycée À Retirer" not in client_vierge.get("/demarrage/etablissements").text


def test_l_assistant_reprend_a_la_bonne_etape(client_vierge):
    _suivre(client_vierge, "/demarrage/profil", nom="Camille", matiere="Éco", annee="2026-2027")
    _suivre(client_vierge, "/demarrage/etablissements", nom="Lycée Exemple", action="ajouter")
    assert client_vierge.get("/demarrage", follow_redirects=False).headers["location"] == "/demarrage/classes"


def test_pages_de_l_assistant_sans_ressource_externe(client_vierge):
    texte = client_vierge.get("/demarrage/profil").text
    assert not re.search(r'(?:src|href)="(?:https?:)?//', texte)
