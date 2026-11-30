from datetime import date

import pytest
from sqlmodel import Session, select

from profsuivi.modeles import AnneeScolaire
from profsuivi.services.annee import (
    annee_active,
    annee_par_defaut,
    definir_annee_active,
    enregistrer_profil,
    lire_profil,
    normaliser_libelle_annee,
    profil_complet,
)
from profsuivi.services.erreurs import ErreurSaisie, ErreursSaisie


@pytest.mark.parametrize(
    ("jour", "attendu"),
    [
        (date(2026, 11, 30), "2026-2027"),
        (date(2027, 1, 5), "2026-2027"),
        (date(2027, 7, 31), "2026-2027"),
        (date(2027, 8, 1), "2027-2028"),
    ],
)
def test_annee_par_defaut(jour, attendu):
    assert annee_par_defaut(jour) == attendu


@pytest.mark.parametrize("saisie", ["2026-2027", " 2026 - 2027 ", "2026/2027", "2026–2027"])
def test_libelle_annee_accepte(saisie):
    assert normaliser_libelle_annee(saisie) == "2026-2027"


@pytest.mark.parametrize("saisie", ["", "2026", "2026-2028", "2027-2026", "année 2026"])
def test_libelle_annee_refuse(saisie):
    with pytest.raises(ErreurSaisie, match="2026-2027"):
        normaliser_libelle_annee(saisie)


def test_enregistrer_profil_et_annee(app_vierge):
    with Session(app_vierge.state.moteur) as session:
        assert not profil_complet(session)
        enregistrer_profil(session, "  Camille   Exemple ", "Économie-gestion", "2026-2027")
        assert lire_profil(session) == {"nom": "Camille Exemple", "matiere": "Économie-gestion"}
        assert annee_active(session).libelle == "2026-2027"
        assert profil_complet(session)


def test_enregistrer_profil_signale_tous_les_champs(app_vierge):
    with Session(app_vierge.state.moteur) as session:
        with pytest.raises(ErreursSaisie) as erreur:
            enregistrer_profil(session, "", " ", "n'importe quoi")
        assert set(erreur.value.erreurs) == {"nom", "matiere", "annee"}
        assert lire_profil(session) == {"nom": "", "matiere": ""}
        assert annee_active(session) is None


def test_une_seule_annee_active(app_vierge):
    with Session(app_vierge.state.moteur) as session:
        definir_annee_active(session, "2026-2027")
        definir_annee_active(session, "2027-2028")
        annees = session.exec(select(AnneeScolaire)).all()
        assert [(a.libelle, a.active) for a in annees] == [("2027-2028", True)]
