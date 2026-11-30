"""Lot 5 : écran Cahier de textes."""

import re
from datetime import date, time

import pytest
from sqlmodel import Session, select

from profsuivi.modeles import Creneau, EvenementHorsEDT, OccurrenceSeance
from profsuivi.services import cahier
from profsuivi.services.annee import annee_active
from profsuivi.services.etablissements import lister

# Dates passées : les séances sont toujours « à valider », quel que soit le jour où les tests tournent.
DEBUT, FIN = date(2026, 11, 2), date(2026, 11, 13)


@pytest.fixture
def ids(app):
    """Remplacement du 2 au 13 novembre 2026 ; G1 le lundi, la classe entière le mercredi."""
    with Session(app.state.moteur) as session:
        lycee = lister(session, annee_active(session))[0]
        lycee.date_debut, lycee.date_fin = DEBUT, FIN
        classe = lycee.classes[0]
        g1, g2 = classe.groupes
        session.add(lycee)
        session.add(Creneau(classe_id=classe.id, groupe_id=g1.id, jour=0, heure_debut=time(8), heure_fin=time(10), intitule="Gestion", salle="B12"))
        session.add(Creneau(classe_id=classe.id, jour=2, heure_debut=time(11), heure_fin=time(12), type="projet", intitule="Réalisation projet"))
        session.commit()
        return {"etab": lycee.id, "classe": classe.id, "g1": g1.id, "g2": g2.id}


def _a_valider(app):
    with Session(app.state.moteur) as session:
        return session.exec(select(OccurrenceSeance).where(OccurrenceSeance.statut == cahier.A_VALIDER).order_by(OccurrenceSeance.date_seance)).all()


def test_seances_a_valider_et_badge_du_menu(client, app, ids):
    page = client.get("/cahier-de-textes").text
    assert "3 séances à valider" in page  # lundis 2 et 9, mercredi 4 (le mercredi 11 est férié)
    assert "Lundi 2 novembre 2026" in page and "Mercredi 4 novembre 2026" in page
    assert "8h00 – 10h00 · G1 · Salle B12" in page
    assert re.search(r'id="badge-cahier" class="badge-menu">3<', page)
    # Le badge est à jour sur les autres écrans aussi.
    assert re.search(r'id="badge-cahier" class="badge-menu">3<', client.get("/").text)


def test_pointer_une_seance_faite(client, app, ids):
    client.get("/cahier-de-textes")
    premiere = _a_valider(app)[0]
    reponse = client.post(f"/cahier-de-textes/seances/{premiere.id}", data={"statut": "faite", "choix": "", "avancement": "entier", "resume": "Découverte du dossier"}, follow_redirects=False)
    assert reponse.status_code == 303 and "ok=seance_pointee" in reponse.headers["location"]
    page = client.get("/cahier-de-textes?mois=2026-11").text
    assert "2 séances à valider" in page
    assert "Découverte du dossier" in page and "1 séance faite (2 h)" in page
    assert re.search(r"G1</span><b>2 h</b>", page)


def test_pointer_avec_htmx(client, app, ids):
    client.get("/cahier-de-textes")
    premiere = _a_valider(app)[0]
    reponse = client.post(f"/cahier-de-textes/seances/{premiere.id}", data={"statut": "annulee", "motif": "greve"}, headers={"HX-Request": "true"})
    assert reponse.status_code == 200
    assert "Annulée · Grève" in reponse.text
    assert 'id="compteur-a-valider"' in reponse.text and "2 séances à valider" in reponse.text
    assert reponse.text.count('hx-swap-oob="true"') == 3  # compteur, heures, badge du menu


def test_erreur_de_pointage(client, app, ids):
    client.get("/cahier-de-textes")
    premiere = _a_valider(app)[0]
    donnees = {"statut": "faite", "choix": "", "avancement": "terminee"}
    reponse = client.post(f"/cahier-de-textes/seances/{premiere.id}", data=donnees)
    assert reponse.status_code == 400 and "Choisis la séance ou l&#39;activité faite" in reponse.text
    # Avec HTMX, l'erreur revient avec le statut 200 (sinon elle ne s'afficherait pas).
    reponse = client.post(f"/cahier-de-textes/seances/{premiere.id}", data=donnees, headers={"HX-Request": "true"})
    assert reponse.status_code == 200 and "Choisis la séance" in reponse.text and 'value="faite" data-commande-visibilite checked' in reponse.text
    assert len(_a_valider(app)) == 3


def test_modifier_puis_remettre_a_valider(client, app, ids):
    client.get("/cahier-de-textes")
    premiere = _a_valider(app)[0]
    client.post(f"/cahier-de-textes/seances/{premiere.id}", data={"statut": "annulee", "motif": "sortie", "precision": "Salon"})
    page = client.get(f"/cahier-de-textes/seances/{premiere.id}").text
    assert "Annulée · Sortie scolaire" in page and 'value="Salon"' in page and "Remettre à valider" in page
    client.post(f"/cahier-de-textes/seances/{premiere.id}/remettre")
    assert len(_a_valider(app)) == 3


def test_evenements_hors_emploi_du_temps(client, app, ids):
    reponse = client.post("/cahier-de-textes/evenements", data={"etablissement": ids["etab"], "type": "rattrapage", "date_evenement": "2026-11-05", "duree": "1h30", "compte": "1", "pour": f"g:{ids['g2']}"}, follow_redirects=False)
    assert reponse.status_code == 303
    client.post("/cahier-de-textes/evenements", data={"etablissement": ids["etab"], "type": "conseil_classe", "date_evenement": "2026-11-06", "duree": "2h", "note": "1er trimestre"})
    page = client.get("/cahier-de-textes").text
    assert "Rattrapage de cours" in page and "compté dans mes heures" in page
    assert "Conseil de classe" in page and "hors heures de cours" in page and "1er trimestre" in page
    assert re.search(r"G2</span><b>1 h 30</b>", page)  # seul le rattrapage compte
    # Durée illisible : refusée, les valeurs saisies restent.
    reponse = client.post("/cahier-de-textes/evenements", data={"etablissement": ids["etab"], "type": "autre", "date_evenement": "2026-11-06", "duree": "longtemps", "note": "Réunion"})
    assert reponse.status_code == 400 and "Indique une durée" in reponse.text and 'value="Réunion"' in reponse.text
    with Session(app.state.moteur) as session:
        evenement = session.exec(select(EvenementHorsEDT).where(EvenementHorsEDT.type == "conseil_classe")).one()
    client.post(f"/cahier-de-textes/evenements/{evenement.id}/supprimer")
    assert "1er trimestre" not in client.get("/cahier-de-textes").text


def test_historique_filtre_par_groupe_et_par_mois(client, app, ids):
    client.get("/cahier-de-textes")
    for occurrence in _a_valider(app):
        client.post(f"/cahier-de-textes/seances/{occurrence.id}", data={"statut": "faite", "avancement": "entier", "resume": f"Séance du {occurrence.date_seance.day}"})
    page_g2 = client.get(f"/cahier-de-textes?pour=g:{ids['g2']}&mois=2026-11").text
    assert "Séance du 4" in page_g2 and "Séance du 2" not in page_g2  # classe entière oui, G1 non
    page_g1 = client.get(f"/cahier-de-textes?pour=g:{ids['g1']}&mois=2026-11").text
    assert "Séance du 2" in page_g1 and "Séance du 9" in page_g1
    assert "Séance du 4" in client.get("/cahier-de-textes?mois=tous").text
    assert "Tout est validé" in client.get("/cahier-de-textes").text


def test_recap_mensuel_telecharge(client, app, ids):
    client.get("/cahier-de-textes")
    reponse = client.post("/cahier-de-textes/recap", data={"etablissement": ids["etab"], "mois": "2026-11"})
    assert reponse.status_code == 200 and reponse.headers["content-type"] == "application/pdf"
    assert reponse.content.startswith(b"%PDF")
    assert "Recap_heures_2026-11_Lycee_Exemple.pdf" in reponse.headers["content-disposition"]
    assert (app.state.emplacements.fichiers / "exports" / "Recap_heures_2026-11_Lycee_Exemple.pdf").is_file()
    assert client.post("/cahier-de-textes/recap", data={"etablissement": ids["etab"], "mois": "pas un mois"}).status_code == 400


def test_sans_emploi_du_temps(client):
    page = client.get("/cahier-de-textes").text
    assert "Tout est pointé" in page and "Tout est validé" in page
