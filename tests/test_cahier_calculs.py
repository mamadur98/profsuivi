"""Lot 5 : règles du cahier de textes (séances à valider, heures faites, effets sur le suivi)."""

from datetime import date, datetime, time

import pytest
from pypdf import PdfReader
from sqlmodel import select

from profsuivi.modeles import Creneau, Dossier, EvenementHorsEDT, JourSansCours, OccurrenceSeance, Seance, StatutSeance
from profsuivi.services import bibliotheque as biblio
from profsuivi.services import cahier
from profsuivi.services import calendrier as cal
from profsuivi.services import exports, suivi
from profsuivi.services import referentiel as refs
from profsuivi.services.annee import annee_active
from profsuivi.services.erreurs import ErreurSaisie
from profsuivi.services.etablissements import lister

# Remplacement du lundi 4 au vendredi 15 janvier 2027 ; « maintenant » : le mercredi 13 à 12 h.
MAINTENANT = datetime(2027, 1, 13, 12, 0)


@pytest.fixture
def cadre(session):
    """Lycée Exemple, classe 1re A (groupes G1, G2) : remplacement de deux semaines et trois créneaux."""
    annee = annee_active(session)
    lycee = lister(session, annee)[0]
    lycee.date_debut, lycee.date_fin = date(2027, 1, 4), date(2027, 1, 15)
    session.add(lycee)
    classe = lycee.classes[0]
    g1, g2 = classe.groupes
    creneaux = {
        "g1_lundi": Creneau(classe_id=classe.id, groupe_id=g1.id, jour=0, heure_debut=time(8), heure_fin=time(10), intitule="Gestion"),
        "g2_mardi": Creneau(classe_id=classe.id, groupe_id=g2.id, jour=1, heure_debut=time(10, 15), heure_fin=time(12, 15), intitule="Gestion"),
        "classe_mercredi": Creneau(classe_id=classe.id, jour=2, heure_debut=time(11), heure_fin=time(12), type="projet", intitule="Projet"),
    }
    session.add_all(creneaux.values())
    session.commit()
    return {"annee": annee, "lycee": lycee, "classe": classe, "g1": g1, "g2": g2, **creneaux}


def _occurrences(session):
    return sorted(session.exec(select(OccurrenceSeance)).all(), key=lambda o: (o.date_seance, o.heure_debut))


def test_les_seances_passees_sont_a_valider(session, cadre):
    assert cahier.synchroniser(session, cadre["annee"], MAINTENANT) == 6
    occurrences = _occurrences(session)
    # Lundi 4, mardi 5, mercredi 6, lundi 11, mardi 12 ; le projet du mercredi 13 (11 h-12 h) se termine à midi.
    assert [(o.date_seance.day, o.intitule) for o in occurrences] == [
        (4, "Gestion"), (5, "Gestion"), (6, "Projet"), (11, "Gestion"), (12, "Gestion"), (13, "Projet"),
    ]  # fmt: skip
    assert all(o.statut == cahier.A_VALIDER for o in occurrences)
    # Une seconde synchronisation ne change rien.
    assert cahier.synchroniser(session, cadre["annee"], MAINTENANT) == 0


def test_une_seance_compte_des_que_son_creneau_est_fini(session, cadre):
    cahier.synchroniser(session, cadre["annee"], datetime(2027, 1, 13, 11, 59))
    assert date(2027, 1, 13) not in {o.date_seance for o in _occurrences(session)}
    cahier.synchroniser(session, cadre["annee"], datetime(2027, 1, 13, 12, 0))
    assert date(2027, 1, 13) in {o.date_seance for o in _occurrences(session)}


def test_ni_vacances_ni_pfmp_ni_apres_la_fin_du_remplacement(session, cadre):
    annee, classe = cadre["annee"], cadre["classe"]
    session.add(JourSansCours(annee_id=annee.id, libelle="Journée banalisée", date_debut=date(2027, 1, 5), date_fin=date(2027, 1, 5)))
    session.commit()
    cal.ajouter_periode(session, classe, cadre["g1"].id, "pfmp", "", "2027-01-11", "2027-01-22")
    cahier.synchroniser(session, annee, datetime(2027, 2, 1, 9, 0))
    jours = [(o.date_seance.day, o.groupe_id) for o in _occurrences(session)]
    assert (5, cadre["g2"].id) not in jours  # journée banalisée
    assert (11, cadre["g1"].id) not in jours  # G1 en PFMP
    assert (12, cadre["g2"].id) in jours  # G2 a cours
    assert max(o.date_seance for o in _occurrences(session)) <= date(2027, 1, 15)  # fin du remplacement


def test_l_emploi_du_temps_change_apres_coup(session, cadre):
    annee = cadre["annee"]
    cahier.synchroniser(session, annee, MAINTENANT)
    faite = next(o for o in _occurrences(session) if o.creneau_id == cadre["g1_lundi"].id)
    cahier.marquer_faite(session, faite, "", cahier.ENTIER, "Présentation")
    # Le créneau du lundi est supprimé : la séance déjà faite reste, l'autre (à valider) disparaît.
    session.delete(cadre["g1_lundi"])
    session.commit()
    cahier.synchroniser(session, annee, MAINTENANT)
    restantes = [o for o in _occurrences(session) if o.intitule == "Gestion" and o.groupe_id == cadre["g1"].id]
    assert [(o.date_seance, o.statut) for o in restantes] == [(date(2027, 1, 4), cahier.FAITE)]
    # Un horaire modifié se reporte sur les séances encore à valider.
    cadre["g2_mardi"].heure_fin = time(12, 45)
    session.add(cadre["g2_mardi"])
    session.commit()
    cahier.synchroniser(session, annee, MAINTENANT)
    assert {o.heure_fin for o in _occurrences(session) if o.groupe_id == cadre["g2"].id} == {time(12, 45)}


def test_heures_faites(session, cadre):
    annee, lycee = cadre["annee"], cadre["lycee"]
    cahier.synchroniser(session, annee, MAINTENANT)
    lundi, mardi, mercredi = _occurrences(session)[:3]
    cahier.marquer_faite(session, lundi, "", cahier.ENTIER, "")
    cahier.marquer_faite(session, mercredi, "", cahier.PARTIE, "")
    cahier.marquer_annulee(session, mardi, "greve")
    cahier.ajouter_evenement(session, lycee, type_="conseil_classe", jour="2027-01-07", duree="1h30", compte=False)
    cahier.ajouter_evenement(session, lycee, type_="rattrapage", jour="2027-01-08", duree="1h", compte=True, pour=f"g:{cadre['g2'].id}")
    heures = cahier.heures_etablissement(session, lycee)
    assert (heures.faites, heures.hors_edt, heures.total) == (120 + 60, 60, 240)
    assert (heures.annulees, heures.nb_annulees, heures.nb_faites, heures.nb_a_valider) == (120, 1, 2, 3)
    assert heures.par_cle == {f"groupe:{cadre['g1'].id}": 120, f"classe:{cadre['classe'].id}": 60, f"groupe:{cadre['g2'].id}": 60}
    # Filtre sur le groupe G1 : ses séances et celles de la classe entière, pas celles de G2.
    g1 = cahier.heures_etablissement(session, lycee, pour=f"g:{cadre['g1'].id}")
    assert (g1.faites, g1.hors_edt, g1.nb_annulees) == (180, 0, 0)
    janvier = cahier.heures_etablissement(session, lycee, *cahier.bornes_mois("2027-01"))
    assert janvier.total == 240
    assert cahier.heures_etablissement(session, lycee, *cahier.bornes_mois("2027-02")).total == 0


@pytest.fixture
def referentiel(session, cadre):
    agora = refs.installer_fourni(session, "bac-pro-agora")
    refs.associer(session, cadre["classe"], agora)
    activite = suivi.activites(agora)[3]  # 2.1
    dossier = Dossier(numero="234", intitule="Stocks", activite_id=activite.id)
    session.add(dossier)
    session.commit()
    seances = [Seance(dossier_id=dossier.id, activite_id=activite.id, numero=n, titre=f"Partie {n}") for n in (1, 2, 3)]
    session.add_all(seances)
    session.commit()
    return {"referentiel": agora, "activite": activite, "seances": seances}


def test_activite_terminee_passe_fait_moi_pour_le_groupe(session, cadre, referentiel):
    cahier.synchroniser(session, cadre["annee"], MAINTENANT)
    lundi = next(o for o in _occurrences(session) if o.groupe_id == cadre["g1"].id)
    activite, seance = referentiel["activite"], referentiel["seances"][2]
    cahier.marquer_faite(session, lundi, f"s:{seance.id}", cahier.TERMINEE, "Fin du dossier")
    classe = cadre["classe"]
    assert suivi.etats(session, classe, cadre["g1"].id, [activite])[activite.id].statut == suivi.FAIT_MOI
    assert suivi.etats(session, classe, cadre["g2"].id, [activite])[activite.id].statut == suivi.A_FAIRE
    ligne = session.exec(select(StatutSeance).where(StatutSeance.seance_id == seance.id)).one()
    assert (ligne.groupe_id, ligne.statut) == (cadre["g1"].id, biblio.FAITE)


def test_seance_faite_met_l_activite_en_cours_pour_toute_la_classe(session, cadre, referentiel):
    cahier.synchroniser(session, cadre["annee"], MAINTENANT)
    projet = next(o for o in _occurrences(session) if o.groupe_id is None)
    activite, seance = referentiel["activite"], referentiel["seances"][0]
    cahier.marquer_faite(session, projet, f"s:{seance.id}", cahier.PARTIE, "")
    classe = cadre["classe"]
    for groupe in (cadre["g1"], cadre["g2"]):
        assert suivi.etats(session, classe, groupe.id, [activite])[activite.id].statut == suivi.EN_COURS
    statuts = {(l.groupe_id, l.statut) for l in session.exec(select(StatutSeance))}
    assert statuts == {(cadre["g1"].id, biblio.EN_COURS), (cadre["g2"].id, biblio.EN_COURS)}


def test_activite_terminee_sans_activite_refusee(session, cadre):
    cahier.synchroniser(session, cadre["annee"], MAINTENANT)
    with pytest.raises(ErreurSaisie):
        cahier.marquer_faite(session, _occurrences(session)[0], "", cahier.TERMINEE, "")
    with pytest.raises(ErreurSaisie):
        cahier.marquer_annulee(session, _occurrences(session)[0], "motif inconnu")


def test_proposition_de_la_seance_prevue(session, cadre, referentiel):
    cahier.synchroniser(session, cadre["annee"], MAINTENANT)
    g1 = [o for o in _occurrences(session) if o.groupe_id == cadre["g1"].id]  # lundis 4 et 11
    s1, s2, s3 = referentiel["seances"]
    assert cahier.proposition(session, g1[1]) == ""  # rien de fait avant
    cahier.marquer_faite(session, g1[0], f"s:{s1.id}", cahier.ENTIER, "")
    assert cahier.proposition(session, g1[1]) == f"s:{s2.id}"  # la suivante du dossier
    cahier.marquer_faite(session, g1[0], f"s:{s1.id}", cahier.PARTIE, "")
    assert cahier.proposition(session, g1[1]) == f"s:{s1.id}"  # à finir
    cahier.marquer_faite(session, g1[0], f"s:{s3.id}", cahier.ENTIER, "")
    assert cahier.proposition(session, g1[1]) == f"a:{referentiel['activite'].id}"  # plus de séance : l'activité
    # Le groupe G2 n'hérite pas de ce que G1 a fait.
    g2 = next(o for o in _occurrences(session) if o.groupe_id == cadre["g2"].id)
    assert cahier.proposition(session, g2) == ""


def test_remettre_a_valider(session, cadre):
    cahier.synchroniser(session, cadre["annee"], MAINTENANT)
    occurrence = _occurrences(session)[0]
    cahier.marquer_annulee(session, occurrence, "sortie", "Salon")
    cahier.remettre_a_valider(session, occurrence)
    assert (occurrence.statut, occurrence.motif, occurrence.resume) == (cahier.A_VALIDER, "", "")


@pytest.mark.parametrize(
    ("texte", "minutes"),
    [("1h30", 90), ("1 h 30", 90), ("2h", 120), ("2 h", 120), ("45 min", 45), ("90", 90), ("2", 120), ("1,5", 90), ("0h45", 45)],
)
def test_lire_une_duree(texte, minutes):
    assert cahier.lire_duree(texte) == minutes


@pytest.mark.parametrize("texte", ["", "beaucoup", "0", "30h", "1h75x"])
def test_duree_invalide(texte):
    with pytest.raises(ErreurSaisie):
        cahier.lire_duree(texte)


def test_mois():
    assert cahier.bornes_mois("2027-02") == (date(2027, 2, 1), date(2027, 2, 28))
    assert cahier.bornes_mois("2026-12") == (date(2026, 12, 1), date(2026, 12, 31))
    assert cahier.nom_mois("2027-01") == "janvier 2027"
    with pytest.raises(ErreurSaisie):
        cahier.bornes_mois("n'importe quoi")


def test_evenement_compte_par_defaut_selon_le_type():
    assert cahier.TYPES_EVENEMENT["conseil_classe"][1] is False
    assert cahier.TYPES_EVENEMENT["rattrapage"][1] is True


def test_recap_mensuel_pdf(app, session, cadre):
    annee, lycee = cadre["annee"], cadre["lycee"]
    cahier.synchroniser(session, annee, MAINTENANT)
    occurrences = _occurrences(session)
    cahier.marquer_faite(session, occurrences[0], "", cahier.ENTIER, "Découverte de l'entreprise")
    cahier.marquer_annulee(session, occurrences[1], "greve")
    cahier.ajouter_evenement(session, lycee, type_="conseil_classe", jour="2027-01-14", duree="1h30", compte=False, note="1er trimestre")
    chemin = exports.recap_mensuel(session, app.state.emplacements, annee, lycee, "2027-01", aujourd_hui=date(2027, 1, 31))
    assert chemin.parent == app.state.emplacements.fichiers / "exports"
    assert chemin.name == "Recap_heures_2027-01_Lycee_Exemple.pdf"
    texte = "\n".join(p.extract_text() for p in PdfReader(chemin).pages)
    for attendu in ("Récapitulatif des heures", "janvier 2027", "Camille Exemple", "Découverte de l'entreprise", "Grève", "Conseil de classe", "1er trimestre", "4 séance(s)"):
        assert attendu in texte, attendu
    assert session.exec(select(EvenementHorsEDT)).one().compte_dans_heures is False
