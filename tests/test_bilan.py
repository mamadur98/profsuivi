"""Lot 11 : exports PDF des écrans et bilan combiné."""

from datetime import date, datetime, time

import pytest
from pypdf import PdfReader
from sqlmodel import Session, select

from profsuivi.modeles import Creneau, DocumentGenere, OccurrenceSeance
from profsuivi.services import bilan, cahier, suivi
from profsuivi.services import referentiel as refs
from profsuivi.services.annee import annee_active
from profsuivi.services.etablissements import lister


def _texte(chemin) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(chemin).pages)


@pytest.fixture
def donnees(app):
    """Remplacement du 2 au 27 novembre 2026, G1 le lundi, G2 le mardi, quelques séances pointées, un document."""
    with Session(app.state.moteur) as session:
        annee = annee_active(session)
        lycee = lister(session, annee)[0]
        lycee.date_debut, lycee.date_fin = date(2026, 11, 2), date(2026, 11, 27)
        session.add(lycee)
        classe = lycee.classes[0]
        g1, g2 = classe.groupes
        session.add(Creneau(classe_id=classe.id, groupe_id=g1.id, jour=0, heure_debut=time(8), heure_fin=time(10), intitule="Gestion"))
        session.add(Creneau(classe_id=classe.id, groupe_id=g2.id, jour=1, heure_debut=time(8), heure_fin=time(10), intitule="Gestion"))
        agora = refs.installer_fourni(session, "bac-pro-agora")
        refs.associer(session, classe, agora)
        session.add(DocumentGenere(titre="Contrôle sur les stocks", type="controle"))
        session.commit()
        activites = suivi.activites(agora)
        suivi.definir(session, classe, activites[0], suivi.VUE_CLASSE, statut=suivi.FAIT_TITULAIRE, evaluee=True)
        cahier.synchroniser(session, annee, datetime(2026, 11, 30, 12))
        occurrences = sorted(session.exec(select(OccurrenceSeance)).all(), key=lambda o: o.date_seance)
        cahier.marquer_faite(session, occurrences[0], f"a:{activites[1].id}", cahier.TERMINEE, "Prospection terminée")
        cahier.marquer_annulee(session, occurrences[1], "greve")
        return {"classe": classe.id, "g1": g1.id, "etab": lycee.id}


def test_bornes_de_la_periode():
    debut, fin = date(2026, 11, 2), date(2027, 2, 12)
    assert bilan.bornes("remplacement", debut, fin, date(2026, 12, 15)) == (debut, date(2026, 12, 15))
    assert bilan.bornes("mois", debut, fin, date(2026, 12, 15)) == (date(2026, 12, 1), date(2026, 12, 31))
    assert bilan.bornes("trimestre", debut, fin, date(2026, 12, 15)) == (debut, date(2026, 12, 31))  # pas avant le remplacement
    assert bilan.bornes("trimestre", debut, fin, date(2027, 1, 20)) == (date(2027, 1, 1), fin)
    assert bilan.bornes("dates", debut, fin, date(2027, 1, 20), "2026-11-10", "2026-11-20") == (date(2026, 11, 10), date(2026, 11, 20))
    assert bilan.bornes("dates", debut, fin, date(2027, 1, 20), "n'importe quoi", "") == (debut, date(2027, 1, 20))


def test_bilan_complet(app, session, donnees):
    reglages = bilan.Reglages(vue=f"c:{donnees['classe']}", periode="dates", debut="2026-11-02", fin="2026-11-27")
    chemin = bilan.bilan(session, app.state.emplacements, annee_active(session), reglages, aujourd_hui=date(2026, 11, 30))
    assert chemin.name == "Bilan_1re_A_2026-11-02_au_2026-11-27.pdf" and chemin.parent.name == "exports"
    texte = _texte(chemin)
    for attendu in ("Bilan complet", "Lycée Exemple", "Camille Exemple", "Sommaire", "Tableau de bord", "Suivi du référentiel",
                    "Cahier de textes", "Calendrier & stages", "Prospection terminée", "Grève", "Heures prévues", "Fait (titulaire)"):  # fmt: skip
        assert attendu in texte, attendu
    assert len(PdfReader(chemin).pages) >= 6  # garde, sommaire, 4 parties
    assert [o.title for o in PdfReader(chemin).outline] == ["Tableau de bord", "Suivi du référentiel", "Cahier de textes", "Calendrier & stages"]


def test_modeles_passation_et_direction(app, session, donnees):
    annee = annee_active(session)
    passation = _texte(bilan.bilan(session, app.state.emplacements, annee, bilan.Reglages(vue=f"g:{donnees['g1']}", modele="passation"), date(2026, 11, 30)))
    assert "Passation au titulaire" in passation and "Activités qui restent à faire" in passation and "Contrôle sur les stocks" in passation
    assert "1.1 " not in passation.split("Activités qui restent à faire")[1].split("Cahier de textes")[0]  # faite : pas dans le reste à faire
    direction = _texte(bilan.bilan(session, app.state.emplacements, annee, bilan.Reglages(vue=f"c:{donnees['classe']}", modele="direction", parties=["suivi", "cahier"]), date(2026, 11, 30)))
    assert "Pour la direction" in direction and "Annulations : Grève (1)." in direction
    assert "Prospection terminée" not in direction and "Tableau de bord" not in direction.split("Sommaire")[1]


def test_exports_depuis_les_ecrans(client, app, donnees):
    reponse = client.post("/exports/bilan", data={"vue": f"c:{donnees['classe']}", "parties": ["tableau", "suivi"], "periode": "remplacement", "modele": "complet"})
    assert reponse.status_code == 200 and reponse.headers["content-type"] == "application/pdf" and reponse.content.startswith(b"%PDF")
    for chemin, donnees_formulaire in (
        ("/exports/suivi", {"classe": donnees["classe"], "vue": donnees["g1"], "bloc": "BC1"}),
        ("/exports/cahier", {"etablissement": donnees["etab"], "pour": f"g:{donnees['g1']}", "mois": "2026-11"}),
        ("/exports/calendrier", {"etablissement": donnees["etab"]}),
    ):
        reponse = client.post(chemin, data=donnees_formulaire)
        assert reponse.status_code == 200 and reponse.content.startswith(b"%PDF"), chemin
    page = client.get("/").text
    assert "Derniers exports" in page and "Calendrier_Lycee_Exemple_2026-2027.pdf" in page
    assert client.get("/exports/fichiers/Calendrier_Lycee_Exemple_2026-2027.pdf").status_code == 200
    assert client.get("/exports/fichiers/..%2Fprofsuivi.db").status_code == 404


def test_boutons_d_export_sur_les_ecrans(client, donnees):
    assert 'action="/exports/suivi"' in client.get(f"/referentiel?classe={donnees['classe']}").text
    assert 'action="/exports/cahier"' in client.get("/cahier-de-textes").text
    assert 'action="/exports/calendrier"' in client.get("/calendrier").text
    page = client.get("/").text
    assert 'action="/exports/bilan"' in page and page.count('name="parties"') == 4
