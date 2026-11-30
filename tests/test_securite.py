from fastapi.testclient import TestClient


def test_hote_inconnu_refuse(app):
    with TestClient(app, base_url="http://site-malveillant.example") as client:
        assert client.get("/").status_code == 400


def test_127_0_0_1_accepte(app):
    with TestClient(app, base_url="http://127.0.0.1:8000") as client:
        assert client.get("/").status_code == 200


def test_formulaire_venant_d_un_autre_site_refuse(client):
    reponse = client.post("/parametres/sauvegarde", headers={"Origin": "https://site-malveillant.example"})
    assert reponse.status_code == 403


def test_formulaire_venant_d_un_autre_port_refuse(client):
    reponse = client.post("/parametres/sauvegarde", headers={"Origin": "http://localhost:3000"})
    assert reponse.status_code == 403


def test_requete_inter_sites_refusee(client):
    reponse = client.post("/parametres/sauvegarde", headers={"Sec-Fetch-Site": "cross-site"})
    assert reponse.status_code == 403


def test_formulaire_de_profsuivi_accepte(client):
    reponse = client.post(
        "/parametres/sauvegarde",
        headers={"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"},
    )
    assert reponse.status_code == 200
