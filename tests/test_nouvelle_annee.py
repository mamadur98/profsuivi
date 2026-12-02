"""Lot 10 : nouvelle année (archivage, remise à zéro, ce que l'on garde) et consultation en lecture seule."""

import io
from datetime import time

import pytest
from sqlmodel import Session, select

from profsuivi.modeles import AnneeScolaire, Classe, Creneau, DocumentGenere, Dossier, Entreprise, Etablissement, Reglage, Seance
from profsuivi.services import bibliotheque as biblio
from profsuivi.services import etablissements as etabs
from profsuivi.services import methodologie
from profsuivi.services import nouvelle_annee as na
from profsuivi.services import referentiel as refs
from profsuivi.services.annee import annee_active, demarrage_termine
from profsuivi.services.erreurs import ErreurSaisie


@pytest.fixture
def annee_remplie(app):
    """L'année 2026-2027 avec un créneau, un contact, un référentiel, une séance (et son fichier), un document, une entreprise et une méthodologie."""
    with Session(app.state.moteur) as session:
        annee = annee_active(session)
        lycee = etabs.lister(session, annee)[0]
        classe = lycee.classes[0]
        etabs.modifier_contacts(session, lycee, {"ddfpt": "M. Exemple"})
        agora = refs.installer_fourni(session, "bac-pro-agora")
        refs.associer(session, classe, agora)
        session.add(Creneau(classe_id=classe.id, jour=0, heure_debut=time(8), heure_fin=time(10), intitule="Gestion"))
        seance = Seance(numero=1, titre="Les stocks")
        session.add(seance)
        session.commit()
        fichier = biblio.ajouter_fichier(session, app.state.emplacements, seance, "cours.txt", io.BytesIO(b"Le stock moyen."))
        session.add_all([Dossier(numero="12"), DocumentGenere(titre="Contrôle"), Entreprise(nom="Atelier Exemple", reelle=False)])
        session.commit()
        methodologie.enregistrer(session, {"habitudes": "Une accroche", "supports": [], "etapes": [], "modeles": []})
        return {"annee": annee.id, "chemin_fichier": biblio.chemin_absolu(app.state.emplacements, fichier)}


def test_nouvelle_annee_en_gardant_tout(app, session, annee_remplie):
    nouvelle = na.demarrer(session, app.state.emplacements, "2027-2028", set(na.A_GARDER))
    ancienne = session.get(AnneeScolaire, annee_remplie["annee"])
    assert (ancienne.active, ancienne.archivee) == (False, True)
    assert (nouvelle.libelle, nouvelle.active, annee_active(session).id) == ("2027-2028", True, nouvelle.id)
    assert not demarrage_termine(session)  # l'assistant s'ouvre pour la nouvelle année
    assert etabs.lister(session, nouvelle) == []  # tout repart de zéro
    assert len(etabs.lister(session, ancienne)) == 1 and len(session.exec(select(Creneau)).all()) == 1  # l'archive est intacte
    assert len(session.exec(select(Seance)).all()) == 1 and annee_remplie["chemin_fichier"].is_file()
    assert len(session.exec(select(DocumentGenere)).all()) == 1 and len(session.exec(select(Entreprise)).all()) == 1
    assert methodologie.lire(session)["habitudes"] == "Une accroche"


def test_nouvelle_annee_sans_garder(app, session, annee_remplie):
    na.demarrer(session, app.state.emplacements, "2027-2028", set())
    assert session.exec(select(Seance)).all() == [] and session.exec(select(Dossier)).all() == []
    assert not annee_remplie["chemin_fichier"].exists()
    assert session.exec(select(DocumentGenere)).all() == [] and session.exec(select(Entreprise)).all() == []
    assert session.get(Reglage, methodologie.CLE) is None
    assert len(refs.lister(session)) == 1  # gardé : l'année archivée en a besoin


def test_reprendre_les_etablissements(app, session, annee_remplie):
    nouvelle = na.demarrer(session, app.state.emplacements, "2027-2028", {"referentiel"}, reprendre=True)
    lycee = etabs.lister(session, nouvelle)[0]
    classe = lycee.classes[0]
    assert (lycee.nom, lycee.date_debut, classe.nom, [g.nom for g in classe.groupes]) == ("Lycée Exemple", None, "1re A", ["G1", "G2"])
    assert classe.referentiel_id is not None and etabs.contacts_par_role(lycee)["ddfpt"] == "M. Exemple"
    assert session.exec(select(Creneau).where(Creneau.classe_id == classe.id)).all() == []  # pas l'emploi du temps
    autre = na.demarrer(session, app.state.emplacements, "2028-2029", set(), reprendre=True)
    assert etabs.lister(session, autre)[0].classes[0].referentiel_id is None


def test_annee_deja_existante(app, session):
    with pytest.raises(ErreurSaisie):
        na.demarrer(session, app.state.emplacements, "2026-2027", set())
    assert na.annee_suivante("2026-2027") == "2027-2028"


def test_ecran_nouvelle_annee(client, app, annee_remplie):
    page = client.get("/nouvelle-annee").text
    assert 'value="2027-2028"' in page and page.count('name="garder"') == 5 and page.count("checked") == 5
    assert client.post("/nouvelle-annee", data={"libelle": "2027-2028", "garder": list(na.A_GARDER)}).status_code == 400  # sans confirmation
    reponse = client.post("/nouvelle-annee", data={"libelle": "2027-2028", "garder": list(na.A_GARDER), "confirmation": "1"}, follow_redirects=False)
    assert reponse.status_code == 303 and reponse.headers["location"] == "/demarrage"
    assert list((app.state.emplacements.sauvegardes).glob("*avant-nouvelle-annee*.zip"))
    assert client.get("/demarrage", follow_redirects=False).headers["location"] == "/demarrage/etablissements"
    assert "Nouvelle année 2027-2028" in client.get("/demarrage/etablissements").text
    assert client.get("/emploi-du-temps", follow_redirects=False).headers["location"] == "/demarrage"


def test_consulter_une_annee_archivee(client, app, annee_remplie):
    client.post("/nouvelle-annee", data={"libelle": "2027-2028", "garder": list(na.A_GARDER), "reprendre": "1", "confirmation": "1"})
    with Session(app.state.moteur) as session:
        from profsuivi.services.annee import terminer_demarrage

        terminer_demarrage(session)
        nouvelle = annee_active(session)
        nouvelle_classe = etabs.lister(session, nouvelle)[0].classes[0].id
    assert "<b>Gestion</b>" not in client.get("/emploi-du-temps").text  # nouvelle année : emploi du temps vide
    page = client.get("/parametres").text
    assert "Années scolaires" in page and "Consulter (lecture seule)" in page
    client.post("/annees/consulter", data={"annee": annee_remplie["annee"]})
    page = client.get("/emploi-du-temps").text
    assert "Année 2026-2027 (archivée) · lecture seule" in page and "<b>Gestion</b>" in page
    with Session(app.state.moteur) as session:
        ancienne_etab = etabs.lister(session, session.get(AnneeScolaire, annee_remplie["annee"]))[0].id
    reponse = client.post("/emploi-du-temps/creneaux", data={"etablissement": ancienne_etab, "pour": "", "jour": 1, "debut": "8h", "fin": "9h"})
    assert reponse.status_code == 403 and "lecture seule" in reponse.text
    client.post("/annees/revenir")
    assert "lecture seule" not in client.get("/emploi-du-temps").text
    assert nouvelle_classe


def test_le_menu_ouvre_la_nouvelle_annee(client):
    assert '<a href="/nouvelle-annee" class="menu-nouvelle-annee">Démarrer une nouvelle année</a>' in client.get("/").text
