import re
from datetime import date

from sqlmodel import Session, select

from profsuivi.modeles import Creneau, JourSansCours
from profsuivi.services import calendrier as cal
from profsuivi.services.annee import annee_active
from profsuivi.services.etablissements import lister


def _ids(client):
    page = client.get("/emploi-du-temps").text
    etab = re.search(r'name="etablissement" value="(\d+)"', page)[1]
    pour = dict((libelle, code) for code, libelle in re.findall(r'<option value="([cg]:\d+)">([^<]+)</option>', page))
    return etab, pour


def _ajouter(client, etab, pour, jour, debut, fin, **autres):
    return client.post("/emploi-du-temps/creneaux", data={"etablissement": etab, "pour": pour, "jour": jour, "debut": debut, "fin": fin, **autres}, follow_redirects=False)


def test_ajouter_modifier_supprimer_un_creneau(client, app):
    etab, pour = _ids(client)
    reponse = _ajouter(client, etab, pour["G2"], 0, "13h10", "15h05", intitule="Gestion-administration", salle="B12")
    assert reponse.status_code == 303
    page = client.get(reponse.headers["location"]).text
    assert "13h10–15h05" in page and "creneau--groupe-2" in page and "Gestion-administration" in page
    assert "1 h 55" in page  # total de la semaine

    identifiant = re.search(r"/emploi-du-temps/creneaux/(\d+)", page)[1]
    client.post(f"/emploi-du-temps/creneaux/{identifiant}", data={"pour": pour["Classe entière"], "jour": 2, "debut": "15:20", "fin": "16:20", "type": "projet", "intitule": "Réalisation projet"})
    page = client.get("/emploi-du-temps").text
    assert "15h20–16h20" in page and "creneau--classe" in page

    client.post(f"/emploi-du-temps/creneaux/{identifiant}/supprimer")
    with Session(app.state.moteur) as session:
        assert session.exec(select(Creneau)).all() == []


def test_creneau_incoherent(client):
    etab, pour = _ids(client)
    reponse = _ajouter(client, etab, pour["G1"], 0, "10h", "9h")
    assert reponse.status_code == 400 and "après l&#39;heure de début" in reponse.text


def test_alternance_a_b(client, app):
    etab, pour = _ids(client)
    client.post("/emploi-du-temps/alternance", data={"etablissement": etab, "active": "1", "premiere_semaine_a": "2027-01-06"})
    _ajouter(client, etab, pour["G1"], 0, "8h", "10h", semaine="A", intitule="Cours A")
    _ajouter(client, etab, pour["G1"], 0, "8h", "10h", semaine="B", intitule="Cours B")
    page_a = client.get(f"/emploi-du-temps?etablissement={etab}&semaine=A").text
    page_b = client.get(f"/emploi-du-temps?etablissement={etab}&semaine=B").text
    assert "Cours A" in page_a and "Cours B" not in page_a
    assert "Cours B" in page_b and "Cours A" not in page_b
    with Session(app.state.moteur) as session:
        assert lister(session, annee_active(session))[0].premiere_semaine_a == date(2027, 1, 4)  # ramené au lundi


def test_alternance_sans_date(client):
    etab, _ = _ids(client)
    reponse = client.post("/emploi-du-temps/alternance", data={"etablissement": etab, "active": "1"})
    assert reponse.status_code == 400


def test_calendrier_heures_prevues_et_pfmp(client, app):
    etab, pour = _ids(client)
    client.post("/calendrier/remplacement", data={"etablissement": etab, "date_debut": "2027-03-01", "date_fin": "2027-03-12"})
    _ajouter(client, etab, pour["G1"], 0, "8h", "10h")
    _ajouter(client, etab, pour["G2"], 1, "8h", "10h")
    page = client.get("/calendrier").text
    assert "Du 1er mars 2027 au 12 mars 2027" in page
    assert re.search(r"Heures prévues</span><b>8 h</b>", page)

    reponse = client.post("/calendrier/periodes", data={"etablissement": etab, "pour": pour["G1"], "type": "pfmp", "date_debut": "2027-03-08", "date_fin": "2027-03-19"}, follow_redirects=False)
    assert reponse.status_code == 303
    page = client.get("/calendrier").text
    assert re.search(r"Heures prévues</span><b>6 h</b>", page)
    assert "− 2 h" in page and "PFMP" in page


def test_import_des_vacances(client, app, monkeypatch):
    donnees = [{"description": "Vacances d'Hiver", "start_date": "2027-02-05T23:00:00+00:00", "end_date": "2027-02-21T23:00:00+00:00", "population": "-"}]
    monkeypatch.setattr(cal, "telecharger_calendrier", lambda annee, zone: donnees)
    reponse = client.post("/calendrier/vacances/importer", data={"zone": "C", "etablissement": ""}, follow_redirects=False)
    assert reponse.status_code == 303
    page = client.get("/calendrier").text
    assert "Vacances d&#39;Hiver" in page and "Calendrier officiel" in page
    assert 'value="C" selected' in page
    with Session(app.state.moteur) as session:
        assert session.exec(select(JourSansCours)).one().date_debut == date(2027, 2, 6)


def test_import_sans_connexion(client, monkeypatch):
    def echec(annee, zone):
        raise cal.ImportImpossible("Le calendrier officiel n'a pas pu être récupéré (pas de connexion Internet ?).")

    monkeypatch.setattr(cal, "telecharger_calendrier", echec)
    reponse = client.post("/calendrier/vacances/importer", data={"zone": "C"})
    assert reponse.status_code == 400 and "pas de connexion Internet" in reponse.text


def test_vacances_a_la_main(client):
    client.post("/calendrier/vacances", data={"libelle": "Journée banalisée", "date_debut": "2027-03-03"})
    assert "Journée banalisée" in client.get("/calendrier").text
    reponse = client.post("/calendrier/vacances", data={"libelle": "", "date_debut": "2027-03-03"})
    assert reponse.status_code == 400
