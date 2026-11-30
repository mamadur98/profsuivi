import io
import json
import re

from sqlmodel import Session

from profsuivi.modeles import Classe
from profsuivi.services import referentiel as refs
from profsuivi.services import suivi
from profsuivi.services.annee import annee_active
from profsuivi.services.etablissements import classes_de_l_annee

HTMX = {"HX-Request": "true"}


def _classe(app) -> Classe:
    with Session(app.state.moteur, expire_on_commit=False) as session:
        classe = classes_de_l_annee(session, annee_active(session))[0]
        _ = list(classe.groupes)  # chargés avant de fermer la session
        return classe


def _installer(client):
    return client.post("/referentiel/gestion/installer", data={"identifiant": "bac-pro-agora"}, follow_redirects=False)


def _activite_id(client, classe_id, code="2.2"):
    texte = client.get(f"/referentiel?classe={classe_id}").text
    return int(re.search(rf'name="activite" value="(\d+)">\s*<button type="submit" class="statut[^"]*"[^>]*Statut de l\'activité {re.escape(code)} ', texte)[1])


def _etat(app, activite_id, vue):
    with Session(app.state.moteur) as session:
        classe = session.get(Classe, _classe(app).id)
        referentiel = session.get(refs.Referentiel, classe.referentiel_id)
        activite = next(a for a in suivi.activites(referentiel) if a.id == activite_id)
        return suivi.etats(session, classe, vue, [activite])[activite_id]


def test_sans_referentiel_l_ecran_propose_d_en_choisir_un(client):
    texte = client.get("/referentiel").text
    assert "Quel référentiel pour la classe 1re A" in texte
    assert "Installer et utiliser" in texte


def test_installer_le_referentiel_fourni_l_associe_aux_classes(client, app):
    reponse = _installer(client)
    assert reponse.headers["location"].endswith("ok=referentiel_installe")
    texte = client.get("/referentiel").text
    assert "1re A · Lycée Exemple · Bac Pro AGOrA" in texte
    assert texte.count('<tr id="activite-') == 9
    for groupe in ("Classe entière", "G1", "G2"):
        assert f">{groupe}</a>" in texte
    assert "0 %" in texte


def test_filtrer_par_bloc(client, app):
    _installer(client)
    texte = client.get(f"/referentiel?classe={_classe(app).id}&bloc=BC2").text
    assert texte.count('<tr id="activite-') == 3
    assert ">BC2</div>" in texte or "BC2" in texte


def test_un_clic_fait_avancer_le_statut_d_un_groupe(client, app):
    _installer(client)
    classe = _classe(app)
    g1, g2 = (g.id for g in classe.groupes)
    activite = _activite_id(client, classe.id)
    reponse = client.post(
        "/referentiel/statut",
        data={"classe": classe.id, "vue": g1, "bloc": "tous", "activite": activite},
        headers=HTMX,
    )
    assert reponse.status_code == 200
    assert reponse.text.lstrip().startswith(f'<tr id="activite-{activite}">')
    assert 'id="jauge-suivi"' in reponse.text and 'hx-swap-oob="true"' in reponse.text
    assert _etat(app, activite, g1).statut == suivi.EN_COURS
    assert _etat(app, activite, g2).statut == suivi.A_FAIRE
    assert _etat(app, activite, suivi.VUE_CLASSE).statut == suivi.EN_COURS


def test_en_vue_classe_entiere_le_clic_change_tous_les_groupes(client, app):
    _installer(client)
    classe = _classe(app)
    g1, g2 = (g.id for g in classe.groupes)
    activite = _activite_id(client, classe.id)
    for _ in range(2):  # à faire → en cours → fait (moi)
        client.post("/referentiel/statut", data={"classe": classe.id, "vue": "classe", "activite": activite}, headers=HTMX)
    assert _etat(app, activite, g1).statut == suivi.FAIT_MOI
    assert _etat(app, activite, g2).statut == suivi.FAIT_MOI
    texte = client.get(f"/referentiel?classe={classe.id}").text
    assert "11 %" in texte  # 1 activité faite sur 9


def test_cocher_evaluee(client, app):
    _installer(client)
    classe = _classe(app)
    g1 = classe.groupes[0].id
    activite = _activite_id(client, classe.id)
    reponse = client.post("/referentiel/evaluee", data={"classe": classe.id, "vue": g1, "activite": activite}, headers=HTMX)
    assert "checked" in reponse.text
    assert _etat(app, activite, g1).evaluee is True
    assert _etat(app, activite, suivi.VUE_CLASSE).evaluee is False


def test_sans_htmx_le_clic_redirige(client, app):
    _installer(client)
    classe = _classe(app)
    activite = _activite_id(client, classe.id)
    reponse = client.post(
        "/referentiel/statut", data={"classe": classe.id, "vue": "classe", "bloc": "BC2", "activite": activite}, follow_redirects=False
    )
    assert reponse.status_code == 303
    assert "bloc=BC2" in reponse.headers["location"]


def test_notes_du_titulaire_enregistrees(client, app):
    _installer(client)
    classe = _classe(app)
    reponse = client.post("/referentiel/notes", data={"classe": classe.id, "notes_titulaire": "BC1 fini et évalué."}, headers=HTMX)
    assert "Enregistré à" in reponse.text
    assert "BC1 fini et évalué.</textarea>" in client.get("/referentiel").text


def test_classe_sans_groupe(client, app):
    _installer(client)
    with Session(app.state.moteur) as session:
        classe = session.get(Classe, _classe(app).id)
        from profsuivi.services.etablissements import ajouter_classe

        nouvelle = ajouter_classe(session, classe.etablissement, "BTS 1", "")
        refs.associer(session, nouvelle, session.get(refs.Referentiel, classe.referentiel_id))
        identifiant = nouvelle.id
    texte = client.get(f"/referentiel?classe={identifiant}").text
    assert ">Classe entière</a>" in texte and ">G1</a>" not in texte
    activite = _activite_id(client, identifiant)
    client.post("/referentiel/statut", data={"classe": identifiant, "vue": "classe", "activite": activite}, headers=HTMX)
    with Session(app.state.moteur) as session:
        classe = session.get(Classe, identifiant)
        referentiel = session.get(refs.Referentiel, classe.referentiel_id)
        activite_ligne = next(a for a in suivi.activites(referentiel) if a.id == activite)
        assert suivi.etats(session, classe, suivi.VUE_CLASSE, [activite_ligne])[activite].statut == suivi.EN_COURS


def test_gestion_importer_exporter_supprimer(client):
    _installer(client)
    page = client.get("/referentiel/gestion").text
    identifiant = re.search(r"/referentiel/gestion/(\d+)/exporter", page)[1]

    export = client.get(f"/referentiel/gestion/{identifiant}/exporter")
    assert export.headers["content-disposition"] == 'attachment; filename="referentiel-bac-pro-agora.json"'
    donnees = json.loads(export.content)
    assert donnees["nom"] == "Bac Pro AGOrA"

    deja = client.post("/referentiel/gestion/importer", files={"fichier": ("r.json", export.content, "application/json")})
    assert deja.status_code == 400 and "déjà installé" in deja.text

    donnees["identifiant"] = "copie-agora"
    donnees["nom"] = "Copie AGOrA"
    importe = client.post(
        "/referentiel/gestion/importer",
        files={"fichier": ("r.json", io.BytesIO(json.dumps(donnees).encode()), "application/json")},
        follow_redirects=False,
    )
    assert importe.status_code == 303
    assert "Copie AGOrA" in client.get("/referentiel/gestion").text

    contenu = client.get(f"/referentiel/gestion/{identifiant}").text
    assert "2.2.5" in contenu and "Établir un état périodique de trésorerie" in contenu

    client.post(f"/referentiel/gestion/{identifiant}/supprimer")
    assert "Bac Pro AGOrA</b>" not in client.get("/referentiel/gestion").text.split("Fournis avec ProfSuivi")[0]


def test_import_d_un_mauvais_fichier(client):
    reponse = client.post("/referentiel/gestion/importer", files={"fichier": ("r.json", b'{"format": "x"}', "application/json")})
    assert reponse.status_code == 400
    assert "Import impossible" in reponse.text


def test_assistant_installe_le_referentiel(client_vierge, app_vierge):
    client_vierge.post("/demarrage/profil", data={"nom": "C", "matiere": "Éco", "annee": "2026-2027"})
    client_vierge.post("/demarrage/etablissements", data={"nom": "Lycée", "action": "suivant"})
    page = client_vierge.get("/demarrage/classes").text
    etab = re.search(r'name="etablissement_id" value="(\d+)"', page)[1]
    client_vierge.post("/demarrage/classes", data={"nom": "1re A", "etablissement_id": etab, "action": "suivant"})
    client_vierge.post("/demarrage/referentiel/installer", data={"identifiant": "bac-pro-agora"})
    assert "Installé pour tes classes" in client_vierge.get("/demarrage/referentiel").text
    with Session(app_vierge.state.moteur) as session:
        assert classes_de_l_annee(session, annee_active(session))[0].referentiel_id is not None
