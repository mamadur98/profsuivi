import io
import re
import zipfile

from sqlmodel import Session, select

from profsuivi.modeles import Seance
from profsuivi.services import methodologie as methodo

from . import fichiers_exemples as ex

HTMX = {"HX-Request": "true"}


def _installer(client):
    client.post("/referentiel/gestion/installer", data={"identifiant": "bac-pro-agora"})


def _id_activite(client, code):
    page = client.get("/bibliotheque/importer").text
    return int(re.search(rf'<option value="(\d+)">{re.escape(code)} · ', page)[1])


def _importer(client, fichiers, **donnees):
    return client.post(
        "/bibliotheque/importer",
        files=[("fichiers", (nom, io.BytesIO(contenu))) for nom, contenu in fichiers],
        data={"decoupage": "fichier", "duree": "2", **donnees},
        follow_redirects=False,
    )


def _seance_id(app, titre):
    with Session(app.state.moteur) as session:
        return session.exec(select(Seance).where(Seance.titre == titre)).one().id


def test_bibliotheque_vide(client):
    texte = client.get("/bibliotheque").text
    assert "Ta bibliothèque est vide" in texte and "Ajouter mes premiers cours" in texte


def test_importer_dans_un_nouveau_dossier_puis_rechercher(client, app):
    _installer(client)
    activite = _id_activite(client, "2.2")
    reponse = _importer(
        client,
        [("Seance 1 - TVA.docx", ex.docx("La déclaration de TVA")), ("Seance 2 - Tresorerie.pdf", ex.pdf("Budget de tresorerie"))],
        activite=str(activite), dossier="nouveau", nouveau_numero="10", nouveau_intitule="La TVA",
    )
    assert reponse.status_code == 303 and "ok=cours_importes" in reponse.headers["location"]
    page = client.get(reponse.headers["location"]).text
    assert "Cours importés" in page
    assert "Dossier 10 · La TVA" in page
    assert "Séance 1</b> · Seance 1 - TVA" in page and "Séance 2</b> · Seance 2 - Tresorerie" in page

    recherche = client.get("/bibliotheque?q=declaration").text
    assert "1 séance trouvée" in recherche and "Seance 1 - TVA" in recherche and "Seance 2 - Tresorerie" not in recherche

    suivi = client.get("/referentiel").text
    assert f'<a href="/bibliotheque?activite={activite}">2 séances</a>' in suivi


def test_import_refuse_un_type_inconnu(client):
    reponse = _importer(client, [("programme.exe", b"MZ")])
    assert reponse.status_code == 400 and "pas pris en charge" in reponse.text


def test_import_sans_fichier(client):
    reponse = client.post("/bibliotheque/importer", data={"duree": "2"})
    assert reponse.status_code == 400 and "au moins un fichier" in reponse.text


def test_modifier_une_seance(client, app):
    _installer(client)
    activite = _id_activite(client, "2.2")
    _importer(client, [("cours.docx", ex.docx("a"))], activite=str(activite))
    identifiant = _seance_id(app, "cours")
    page = client.get(f"/bibliotheque/seances/{identifiant}").text
    competence = re.search(r'name="competences" value="(\d+)"> <span><b>2\.2\.5</b>', page)[1]
    reponse = client.post(
        f"/bibliotheque/seances/{identifiant}",
        data={"titre": "Le budget de trésorerie", "numero": "4", "duree": "1,5", "activite": str(activite), "dossier": "", "notes": "", "competences": competence},
        follow_redirects=False,
    )
    assert reponse.status_code == 303
    page = client.get(reponse.headers["location"]).text
    assert "Séance 4 · Le budget de trésorerie" in page
    assert f'value="{competence}" checked' in page
    assert 'name="duree" value="1,5"' in page


def test_modifier_une_seance_avec_une_erreur(client, app):
    _importer(client, [("cours.docx", ex.docx("a"))])
    identifiant = _seance_id(app, "cours")
    reponse = client.post(f"/bibliotheque/seances/{identifiant}", data={"titre": "", "numero": "1", "duree": "2"})
    assert reponse.status_code == 400 and "Donne un titre" in reponse.text


def test_fichiers_d_une_seance(client, app, monkeypatch):
    _importer(client, [("a.docx", ex.docx("a")), ("b.pdf", ex.pdf("b"))])
    a, b = _seance_id(app, "a"), _seance_id(app, "b")
    page = client.get(f"/bibliotheque/seances/{a}").text
    fichier = re.search(r'/bibliotheque/fichiers/(\d+)/ouvrir', page)[1]

    telecharge = client.get(f"/bibliotheque/fichiers/{fichier}")
    assert telecharge.status_code == 200 and telecharge.content == ex.docx("a")[:0] + telecharge.content
    assert 'filename="a.docx"' in telecharge.headers["content-disposition"]

    ouverts = []
    monkeypatch.setattr("profsuivi.routes.bibliotheque.ouvrir_dans_explorateur", ouverts.append)
    client.post(f"/bibliotheque/fichiers/{fichier}/ouvrir")
    assert ouverts and ouverts[0].name == "a.docx"

    client.post(f"/bibliotheque/seances/{a}/fichiers", files=[("fichiers", ("c.txt", b"texte"))])
    assert "c.txt" in client.get(f"/bibliotheque/seances/{a}").text

    client.post(f"/bibliotheque/fichiers/{fichier}/deplacer", data={"seance": b})
    assert "a.docx" in client.get(f"/bibliotheque/seances/{b}").text

    client.post(f"/bibliotheque/fichiers/{fichier}/supprimer")
    assert client.get(f"/bibliotheque/fichiers/{fichier}").status_code == 404


def test_statut_d_une_seance_en_un_clic(client, app):
    _installer(client)
    _importer(client, [("a.docx", ex.docx("a"))], activite=str(_id_activite(client, "1.1")))
    identifiant = _seance_id(app, "a")
    page = client.get("/bibliotheque").text
    classe, groupe = re.search(r'name="classe" value="(\d+)">\s*<input type="hidden" name="groupe" value="(\d+)"', page).groups()
    reponse = client.post(f"/bibliotheque/seances/{identifiant}/statut", data={"classe": classe, "groupe": groupe}, headers=HTMX)
    assert reponse.status_code == 200 and "G1 · En cours" in reponse.text


def test_supprimer_une_seance(client, app):
    _importer(client, [("a.docx", ex.docx("a"))])
    identifiant = _seance_id(app, "a")
    reponse = client.post(f"/bibliotheque/seances/{identifiant}/supprimer", follow_redirects=False)
    assert reponse.headers["location"] == "/bibliotheque?ok=seance_supprimee"
    assert client.get(f"/bibliotheque/seances/{identifiant}").status_code == 404


def test_methodologie(client, session):
    page = client.get("/bibliotheque/methodologie").text
    assert "Déroulé type" in page and "Nouvelle étape" in page
    donnees = {
        "etape_titre": ["Accroche", "Activité", "Synthèse"],
        "etape_duree": ["10", "60", "15"],
        "etape_description": ["", "En binôme", ""],
        "habitudes": "Toujours une entreprise fil rouge",
        "supports": ["Fiche élève", "Trace écrite"],
        "action": "descendre:0",
    }
    reponse = client.post("/bibliotheque/methodologie", data=donnees, follow_redirects=False)
    assert reponse.status_code == 303
    enregistree = methodo.lire(session)
    assert [e["titre"] for e in enregistree["etapes"]] == ["Activité", "Accroche", "Synthèse"]
    assert enregistree["supports"] == ["Fiche élève", "Trace écrite"]
    page = client.get(reponse.headers["location"]).text
    assert "Durée totale : 1 h 25" in page and "Méthodologie enregistrée" in page


def test_la_sauvegarde_contient_les_cours(client):
    _importer(client, [("mon cours.docx", ex.docx("a"))])
    with zipfile.ZipFile(io.BytesIO(client.post("/parametres/sauvegarde").content)) as archive:
        assert any(nom.startswith("fichiers/cours/") and nom.endswith("/mon cours.docx") for nom in archive.namelist())
