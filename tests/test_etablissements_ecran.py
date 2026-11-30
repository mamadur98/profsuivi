import re

from sqlmodel import Session

from profsuivi.services import etablissements as etabs
from profsuivi.services.annee import annee_active

HTMX = {"HX-Request": "true"}


def _lycee(app):
    with Session(app.state.moteur) as session:
        return etabs.lister(session, annee_active(session))[0].id


def _recharger(app, identifiant):
    with Session(app.state.moteur) as session:
        etablissement = session.get(etabs.Etablissement, identifiant)
        return {
            "nom": etablissement.nom,
            "ville": etablissement.ville,
            "debut": etablissement.date_debut,
            "fin": etablissement.date_fin,
            "fin_inconnue": etablissement.fin_inconnue,
            "infos": etablissement.infos_pratiques,
            "contacts": etabs.contacts_par_role(etablissement),
            "classes": [(c.nom, [g.nom for g in c.groupes], c.salles) for c in etablissement.classes],
        }


def test_liste_et_fiche(client, app):
    texte = client.get("/etablissements").text
    assert "Lycée Exemple" in texte
    assert 'class="carte-etab choisi"' in texte
    assert "Exempleville · Période à préciser" in texte
    assert "badge--statut-en-cours" in texte
    for libelle in ("Prof titulaire", "DDFPT (chef de travaux)", "Professeur principal", "Vie scolaire / CPE"):
        assert libelle in texte
    assert client.get(f"/etablissements/{_lycee(app)}").status_code == 200


def test_etablissement_inconnu(client):
    assert client.get("/etablissements/999").status_code == 404


def test_ajouter_un_etablissement(client):
    reponse = client.post("/etablissements", data={"nom": "Lycée Nouveau"}, follow_redirects=False)
    assert reponse.status_code == 303
    page = client.get(reponse.headers["location"])
    assert "Établissement ajouté" in page.text
    assert '<h2 id="titre-fiche" class="titre-fiche">Lycée Nouveau</h2>' in page.text


def test_ajouter_un_etablissement_sans_nom(client):
    reponse = client.post("/etablissements", data={"nom": " "})
    assert reponse.status_code == 400
    assert "Indique le nom de l&#39;établissement." in reponse.text


def test_enregistrement_automatique_de_la_periode(client, app):
    identifiant = _lycee(app)
    reponse = client.post(
        f"/etablissements/{identifiant}/enregistrer",
        data={"section": "periode", "date_debut": "2027-01-05", "fin_inconnue": "1"},
        headers=HTMX,
    )
    assert reponse.status_code == 200
    assert "Enregistré à" in reponse.text
    # L'en-tête de la fiche est renvoyé pour être mis à jour à l'écran (hx-swap-oob).
    assert 'id="entete-etab"' in reponse.text and 'hx-swap-oob="true"' in reponse.text
    assert "(fin pas encore connue)" in reponse.text
    donnees = _recharger(app, identifiant)
    assert (str(donnees["debut"]), donnees["fin"], donnees["fin_inconnue"]) == ("2027-01-05", None, True)


def test_enregistrement_automatique_refuse_une_periode_incoherente(client, app):
    identifiant = _lycee(app)
    reponse = client.post(
        f"/etablissements/{identifiant}/enregistrer",
        data={"section": "periode", "date_debut": "2027-03-01", "date_fin": "2027-01-01"},
        headers=HTMX,
    )
    assert reponse.status_code == 200
    assert "etat--erreur" in reponse.text
    assert "après la date de début" in reponse.text
    assert _recharger(app, identifiant)["debut"] is None


def test_enregistrement_sans_htmx_redirige(client, app):
    identifiant = _lycee(app)
    reponse = client.post(
        f"/etablissements/{identifiant}/enregistrer",
        data={"section": "identite", "nom": "Lycée Renommé", "ville": "Ailleurs"},
        follow_redirects=False,
    )
    assert reponse.status_code == 303
    assert _recharger(app, identifiant)["nom"] == "Lycée Renommé"
    assert "Modifications enregistrées" in client.get(reponse.headers["location"]).text


def test_enregistrement_sans_htmx_avec_erreur(client, app):
    reponse = client.post(
        f"/etablissements/{_lycee(app)}/enregistrer", data={"section": "identite", "nom": "", "ville": ""}
    )
    assert reponse.status_code == 400
    assert "ne peut pas être vide" in reponse.text


def test_contacts_et_infos_pratiques(client, app):
    identifiant = _lycee(app)
    client.post(
        f"/etablissements/{identifiant}/enregistrer",
        data={"section": "contacts", "contact_titulaire": "M. Exemple, mail", "contact_vie_scolaire": "Vie scolaire, poste 12"},
        headers=HTMX,
    )
    client.post(
        f"/etablissements/{identifiant}/enregistrer",
        data={"section": "infos", "infos_pratiques": "Sonneries : 8h00, 9h00\nCode : à demander"},
        headers=HTMX,
    )
    donnees = _recharger(app, identifiant)
    assert donnees["contacts"]["titulaire"] == "M. Exemple, mail"
    assert donnees["contacts"]["vie_scolaire"] == "Vie scolaire, poste 12"
    assert donnees["infos"] == "Sonneries : 8h00, 9h00\nCode : à demander"
    page = client.get(f"/etablissements/{identifiant}").text
    assert 'value="M. Exemple, mail"' in page
    assert "Code : à demander</textarea>" in page


def test_section_inconnue(client, app):
    reponse = client.post(f"/etablissements/{_lycee(app)}/enregistrer", data={"section": "autre"}, headers=HTMX)
    assert reponse.status_code == 400


def test_ajouter_modifier_supprimer_une_classe(client, app):
    identifiant = _lycee(app)
    reponse = client.post(
        f"/etablissements/{identifiant}/classes",
        data={"nom": "Tle B", "groupes": "", "salles": "C01"},
        follow_redirects=False,
    )
    assert reponse.headers["location"].endswith("?ok=classe_ajoutee#classes")
    classes = _recharger(app, identifiant)["classes"]
    assert ("Tle B", [], "C01") in classes

    page = client.get(f"/etablissements/{identifiant}").text
    id_classe = re.search(rf"/etablissements/{identifiant}/classes/(\d+)/supprimer\" data-confirmer=\"Supprimer la classe Tle B", page)[1]

    client.post(f"/etablissements/{identifiant}/classes/{id_classe}", data={"nom": "Tle B", "groupes": "X, Y", "salles": ""})
    assert ("Tle B", ["X", "Y"], "") in _recharger(app, identifiant)["classes"]

    client.post(f"/etablissements/{identifiant}/classes/{id_classe}/supprimer")
    assert all(nom != "Tle B" for nom, _, _ in _recharger(app, identifiant)["classes"])


def test_classe_en_double_affiche_l_erreur(client, app):
    reponse = client.post(f"/etablissements/{_lycee(app)}/classes", data={"nom": "1re a"})
    assert reponse.status_code == 400
    assert "existe déjà" in reponse.text
    assert 'value="1re a"' in reponse.text


def test_supprimer_un_etablissement(client, app):
    identifiant = _lycee(app)
    reponse = client.post(f"/etablissements/{identifiant}/supprimer", follow_redirects=False)
    assert reponse.headers["location"] == "/etablissements?ok=etablissement_supprime"
    page = client.get(reponse.headers["location"]).text
    assert "Aucun établissement" in page
    assert "Lycée Exemple" not in page


def test_un_etablissement_d_une_autre_annee_est_introuvable(client, app):
    from profsuivi.modeles import AnneeScolaire, Etablissement

    with Session(app.state.moteur) as session:
        ancienne = AnneeScolaire(libelle="2025-2026", active=False, archivee=True)
        session.add(ancienne)
        session.commit()
        autre = Etablissement(annee_id=ancienne.id, nom="Ancien lycée")
        session.add(autre)
        session.commit()
        identifiant = autre.id
    assert client.get(f"/etablissements/{identifiant}").status_code == 404
    assert "Ancien lycée" not in client.get("/etablissements").text
