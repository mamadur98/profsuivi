"""Lot 6 : tableau de bord (jauges, alertes, chiffres clés)."""

import re
from datetime import date, datetime, time

from sqlmodel import Session, select

from profsuivi.modeles import Creneau, Dossier, OccurrenceSeance, Seance
from profsuivi.services import cahier, suivi, tableau
from profsuivi.services import referentiel as refs
from profsuivi.services.annee import annee_active
from profsuivi.services.etablissements import classes_de_l_annee, lister


def test_pas_de_retard_quand_les_heures_suffisent():
    assert tableau.calculer_retard(600, [("BC1", 360)], 360) is None
    assert tableau.calculer_retard(0, [], 360) is None


def test_retard_compte_les_activites_qui_ne_rentrent_plus():
    restantes = [("BC2", 360), ("BC3", 360), ("BC3", 360), ("BC3", 360)]
    retard = tableau.calculer_retard(40 * 60 // 2, restantes, 360)  # 20 h pour 4 activités de 6 h
    assert (retard.activites_restantes, retard.manquantes, retard.blocs) == (4, 1, ["BC3"])
    assert retard.texte == "il reste 20 h pour 4 activités. À ce rythme, il manquera environ 1 activité (BC3)."
    retard = tableau.calculer_retard(5 * 60, restantes, 360)
    assert retard.manquantes == 4 and retard.blocs == ["BC2", "BC3"]


def test_equilibre_entre_groupes():
    assert tableau.calculer_equilibre([("P1", 600, 3)]) is None
    assert tableau.calculer_equilibre([("P1", 600, 3), ("P2", 480, 2)]) is None  # 2 h d'écart : pas plus de 2 h
    ecart = tableau.calculer_equilibre([("P1", 600, 3), ("P2", 470, 3)])
    assert (ecart.en_retard, ecart.en_avance, ecart.ecart_heures) == ("P2", "P1", 130)
    assert ecart.texte == "Le groupe P2 a 2 h 10 de moins que P1."
    ecart = tableau.calculer_equilibre([("P1", 600, 5), ("P2", 600, 3)])
    assert (ecart.en_retard, ecart.ecart_activites) == ("P2", 2)
    assert "2 activités terminées de moins" in ecart.texte


def test_duree_moyenne_d_une_activite(session):
    assert tableau.duree_moyenne_activite(session) == 360  # bibliothèque vide : 6 h
    agora = refs.installer_fourni(session, "bac-pro-agora")
    a1, a2 = suivi.activites(agora)[:2]
    session.add_all([Seance(activite_id=a1.id, duree_min=120), Seance(activite_id=a1.id, duree_min=120), Seance(activite_id=a2.id, duree_min=480)])
    session.commit()
    assert tableau.duree_moyenne_activite(session) == 360  # (240 + 480) / 2


def _cadre(session, debut=date(2026, 11, 2), fin=date(2026, 11, 27)):
    annee = annee_active(session)
    lycee = lister(session, annee)[0]
    lycee.date_debut, lycee.date_fin = debut, fin
    classe = lycee.classes[0]
    g1, g2 = classe.groupes
    session.add(lycee)
    session.add(Creneau(classe_id=classe.id, groupe_id=g1.id, jour=0, heure_debut=time(8), heure_fin=time(10), intitule="Gestion"))
    session.add(Creneau(classe_id=classe.id, groupe_id=g2.id, jour=1, heure_debut=time(8), heure_fin=time(10), intitule="Gestion"))
    agora = refs.installer_fourni(session, "bac-pro-agora")
    refs.associer(session, classe, agora)
    session.commit()
    return annee, classe, g1, g2, agora


def test_tableau_complet(session):
    annee, classe, g1, g2, agora = _cadre(session)
    activites = suivi.activites(agora)
    for a in activites[:3]:
        suivi.definir(session, classe, a, suivi.VUE_CLASSE, statut=suivi.FAIT_TITULAIRE, evaluee=True)
    cahier.synchroniser(session, annee, datetime(2026, 11, 30, 12))
    occurrences = sorted(session.exec(select(OccurrenceSeance)).all(), key=lambda o: o.date_seance)
    for o in occurrences:  # G1 : lundis 2, 9, 16, 23 ; G2 : mardis 3, 10, 17, 24
        if o.groupe_id == g2.id and o.date_seance.day == 17:
            cahier.marquer_annulee(session, o, "greve")
        else:
            cahier.marquer_faite(session, o, f"a:{activites[3].id}", cahier.ENTIER, "")
    vue = tableau.lire_vue(classes_de_l_annee(session, annee), f"c:{classe.id}")
    tdb = tableau.construire(session, annee, vue, aujourd_hui=date(2026, 11, 30))
    assert (tdb.compteurs.total, tdb.compteurs.fait_titulaire) == (9, 3)
    assert [b.code for b in tdb.blocs] == ["BC1", "BC2", "BC3"] and tdb.blocs[0].compteurs.pct_fait == 100
    assert tdb.heures.total == 7 * 120 and tdb.prevu == 8 * 120 and tdb.restant == 0
    assert tdb.annulees == 1 and tdb.a_valider == 0
    assert tdb.equilibre is None  # 2 h d'écart exactement : pas d'alerte
    assert len(tdb.retards) == 2  # plus aucune heure, 6 activités restantes pour chaque groupe
    assert tdb.retards[0].texte.startswith("G1 : il reste 0 h pour 6 activités")
    assert len(tdb.dernieres) == 3 and tdb.dernieres[0][0].date_seance == date(2026, 11, 24)
    # Vue d'un groupe : ses heures seulement.
    vue_g2 = tableau.lire_vue(classes_de_l_annee(session, annee), f"g:{g2.id}")
    assert tableau.construire(session, annee, vue_g2, aujourd_hui=date(2026, 11, 30)).heures.total == 3 * 120


def test_alerte_equilibre_avec_sa_cause(session):
    annee, classe, g1, g2, agora = _cadre(session)
    cahier.synchroniser(session, annee, datetime(2026, 11, 30, 12))
    for o in session.exec(select(OccurrenceSeance)).all():
        if o.groupe_id == g2.id and o.date_seance.day in (10, 17):
            cahier.marquer_annulee(session, o, "greve")
        else:
            cahier.marquer_faite(session, o, "", cahier.ENTIER, "")
    vue = tableau.lire_vue(classes_de_l_annee(session, annee), f"c:{classe.id}")
    equilibre = tableau.construire(session, annee, vue, aujourd_hui=date(2026, 11, 30)).equilibre
    assert equilibre.texte == "Le groupe G2 a 4 h de moins que G1 (séance annulée le 17 novembre, grève)."


def test_ecran_tableau_de_bord(client, app):
    with Session(app.state.moteur) as session:
        annee, classe, g1, g2, agora = _cadre(session, date(2026, 11, 2), date(2026, 11, 13))
        dossier = Dossier(numero="7", intitule="Stocks")
        session.add(dossier)
        session.commit()
        ids = (classe.id, g1.id)
    page = client.get("/").text
    assert "Bonjour Camille Exemple" in page
    assert "0 %" in page and "du référentiel" in page
    assert "sur 8 h prévues" in page  # G1 les lundis 2 et 9, G2 les mardis 3 et 10
    assert "BC1" in page and "Par bloc de compétences" in page
    assert re.search(r"4 séances à pointer dans le cahier de textes", page)
    assert f'<option value="g:{ids[1]}"' in page
    page_g1 = client.get(f"/?vue=g:{ids[1]}").text
    assert "sur 4 h prévues" in page_g1 and "2 séances à pointer" in page_g1

