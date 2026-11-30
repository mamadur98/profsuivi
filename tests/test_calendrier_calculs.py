from datetime import date, time

import pytest

from profsuivi.modeles import Creneau, JourSansCours, Periode
from profsuivi.services import calendrier as cal
from profsuivi.services.erreurs import ErreurSaisie


def _creneau(jour, debut, fin, groupe=None, semaine="AB", type_="cours", classe=1, id_=None):
    return Creneau(id=id_, classe_id=classe, groupe_id=groupe, jour=jour, heure_debut=cal.lire_heure(debut), heure_fin=cal.lire_heure(fin), semaine=semaine, type=type_)


@pytest.mark.parametrize(("texte", "attendu"), [("8h00", time(8, 0)), ("8h", time(8, 0)), ("13:10", time(13, 10)), ("09:55", time(9, 55)), (" 15h20 ", time(15, 20))])
def test_lire_heure(texte, attendu):
    assert cal.lire_heure(texte) == attendu


@pytest.mark.parametrize("texte", ["", "midi", "25h00", "8h75"])
def test_heure_invalide(texte):
    with pytest.raises(ErreurSaisie):
        cal.lire_heure(texte)


def test_duree_d_un_creneau():
    assert cal.duree_min(_creneau(0, "13h10", "15h05")) == 115
    assert cal.ecrire_heure(time(8, 5)) == "8h05"


def test_jours_feries_2027():
    assert cal.paques(2027) == date(2027, 3, 28)
    feries = cal.jours_feries(2027)
    assert feries[date(2027, 3, 29)] == "Lundi de Pâques"
    assert feries[date(2027, 5, 6)] == "Ascension"
    assert feries[date(2027, 5, 17)] == "Lundi de Pentecôte"
    assert len(feries) == 11


def test_feries_de_l_annee_scolaire_en_semaine_seulement():
    feries = cal.feries_annee_scolaire("2026-2027")
    assert date(2026, 11, 11) in feries and date(2027, 5, 1) not in feries  # 1er mai 2027 : un samedi
    assert all(j.weekday() < 5 and date(2026, 9, 1) <= j <= date(2027, 7, 31) for j in feries)


def test_alternance_a_b_en_sautant_les_vacances():
    # Une semaine de vacances : du samedi 13 au dimanche 21 février 2027.
    off = cal.jours_off([JourSansCours(annee_id=1, libelle="Hiver", date_debut=date(2027, 2, 13), date_fin=date(2027, 2, 21))], [])
    premiere_a = date(2027, 1, 4)
    assert cal.type_semaine(date(2027, 1, 6), premiere_a, off) == "A"
    assert cal.type_semaine(date(2027, 1, 11), premiere_a, off) == "B"
    assert cal.type_semaine(date(2027, 2, 1), premiere_a, off) == "A"  # 5e semaine de cours
    assert cal.type_semaine(date(2027, 2, 8), premiere_a, off) == "B"
    # La semaine du 15 février est en vacances : la reprise du 22 continue l'alternance (A, et non B).
    assert cal.type_semaine(date(2027, 2, 22), premiere_a, off) == "A"
    assert cal.type_semaine(date(2027, 2, 22), premiere_a, set()) == "B"  # sans vacances, ce serait B
    assert cal.type_semaine(date(2026, 12, 28), premiere_a, off) == "B"  # avant la première semaine A


def test_heures_prevues_sur_deux_semaines_avec_alternance():
    creneaux = [
        _creneau(0, "13h10", "15h05", groupe=2, semaine="A", id_=1),  # P2, semaine A, 1 h 55
        _creneau(0, "13h10", "15h05", groupe=1, semaine="B", id_=2),  # P1, semaine B
        _creneau(1, "14h10", "15h05", groupe=1, type_="ap", id_=3),  # AP chaque semaine, 55 min
    ]
    bilan = cal.calculer(creneaux, date(2027, 1, 4), date(2027, 1, 17), set(), [], date(2027, 1, 4))
    assert bilan.prevu == 115 + 115 + 55 * 2
    assert bilan.par_cle == {"groupe:2": 115, "groupe:1": 115, "ap": 110}


def test_vacances_feries_et_pfmp_sont_deduits():
    creneaux = [_creneau(0, "8h", "10h", groupe=1, id_=1), _creneau(0, "10h", "11h", id_=2), _creneau(0, "11h", "12h", groupe=2, id_=3)]
    lundis = [date(2027, 3, 1), date(2027, 3, 8), date(2027, 3, 15), date(2027, 3, 22), date(2027, 3, 29)]
    off = {date(2027, 3, 29)}  # lundi de Pâques
    pfmp_g1 = Periode(id=7, classe_id=1, groupe_id=1, type="pfmp", date_debut=date(2027, 3, 8), date_fin=date(2027, 3, 19))
    bilan = cal.calculer(creneaux, lundis[0], date(2027, 3, 31), off, [pfmp_g1], None)
    assert bilan.brut == 5 * 240
    assert bilan.vacances == 240
    # PFMP du groupe 1 : seuls ses créneaux sont retirés ; la classe entière et le groupe 2 ont cours.
    assert bilan.periodes == 2 * 120 and bilan.par_periode == {7: 240}
    assert bilan.prevu == 5 * 240 - 240 - 240
    pfmp_classe = Periode(id=8, classe_id=1, groupe_id=None, type="pfmp", date_debut=date(2027, 3, 8), date_fin=date(2027, 3, 8))
    assert cal.calculer(creneaux, lundis[1], lundis[1], set(), [pfmp_classe], None).prevu == 0


def test_totaux_d_une_semaine_type():
    creneaux = [_creneau(0, "8h", "10h", groupe=1, semaine="A"), _creneau(0, "10h", "11h", semaine="B"), _creneau(1, "8h", "9h", type_="ap", groupe=1)]
    assert cal.totaux_semaine(creneaux, "A") == {"total": 180, "groupe:1": 120, "ap": 60}
    assert cal.totaux_semaine(creneaux, None)["total"] == 240


def test_interpreter_le_calendrier_officiel():
    enregistrements = [
        {"description": "Vacances de Noël", "start_date": "2026-12-18T23:00:00+00:00", "end_date": "2027-01-03T23:00:00+00:00", "population": "-", "location": "Paris"},
        {"description": "Vacances de Noël", "start_date": "2026-12-18T23:00:00+00:00", "end_date": "2027-01-03T23:00:00+00:00", "population": "-", "location": "Créteil"},
        {"description": "Vacances de Noël", "start_date": "2026-12-11T23:00:00+00:00", "end_date": "2027-01-03T23:00:00+00:00", "population": "-", "location": "Autre"},
        {"description": "Pont de l'Ascension", "start_date": "2027-05-06T22:00:00+00:00", "end_date": "2027-05-06T22:00:00+00:00", "population": "-"},
        {"description": "Vacances d'Été", "start_date": "2027-07-02T22:00:00+00:00", "end_date": "2027-08-31T22:00:00+00:00", "population": "Enseignants"},
        {"description": "Vacances d'Été", "start_date": "2027-07-02T22:00:00+00:00", "end_date": "2027-09-01T22:00:00+00:00", "population": "Élèves"},
        {"description": "Donnée abîmée", "start_date": "pas une date"},
    ]
    assert cal.interpreter_calendrier(enregistrements) == [
        ("Vacances de Noël", date(2026, 12, 19), date(2027, 1, 3)),
        ("Pont de l'Ascension", date(2027, 5, 7), date(2027, 5, 7)),
        ("Vacances d'Été", date(2027, 7, 3), date(2027, 9, 1)),
    ]
