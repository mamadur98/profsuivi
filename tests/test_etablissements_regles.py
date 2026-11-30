from datetime import date

import pytest
from sqlmodel import select

from profsuivi.modeles import Classe, Contact, Etablissement, Groupe
from profsuivi.services import etablissements as etabs
from profsuivi.services.annee import annee_active
from profsuivi.services.erreurs import ErreurSaisie

AUJOURD_HUI = date(2027, 2, 1)


def _etab(**periode) -> Etablissement:
    return Etablissement(annee_id=1, nom="Lycée", **periode)


# --- Statut et période --------------------------------------------------------------


@pytest.mark.parametrize(
    ("periode", "statut"),
    [
        ({}, etabs.EN_COURS),
        ({"date_debut": date(2027, 1, 5)}, etabs.EN_COURS),
        ({"date_debut": date(2027, 3, 1)}, etabs.A_VENIR),
        ({"date_debut": date(2027, 1, 5), "date_fin": date(2027, 1, 31)}, etabs.TERMINE),
        ({"date_debut": date(2027, 1, 5), "date_fin": date(2027, 2, 1)}, etabs.EN_COURS),
        ({"date_debut": date(2027, 1, 5), "date_fin": date(2027, 1, 31), "fin_inconnue": True}, etabs.EN_COURS),
    ],
)
def test_statut_deduit_des_dates(periode, statut):
    assert etabs.statut(_etab(**periode), AUJOURD_HUI) == statut


@pytest.mark.parametrize(
    ("periode", "texte"),
    [
        ({}, "Période à préciser"),
        ({"date_debut": date(2027, 1, 5)}, "Depuis le 5 janvier 2027"),
        ({"date_debut": date(2027, 3, 1)}, "À partir du 1er mars 2027"),
        ({"date_debut": date(2027, 1, 5), "fin_inconnue": True}, "Depuis le 5 janvier 2027 (fin pas encore connue)"),
        ({"date_debut": date(2027, 1, 5), "date_fin": date(2027, 4, 30)}, "Du 5 janvier 2027 au 30 avril 2027"),
        ({"date_fin": date(2027, 4, 30)}, "Jusqu'au 30 avril 2027"),
    ],
)
def test_texte_periode(periode, texte):
    assert etabs.texte_periode(_etab(**periode), AUJOURD_HUI) == texte


def test_liste_en_cours_puis_a_venir_puis_termines(session):
    annee = annee_active(session)
    etabs.ajouter(session, annee, "A termine")
    etabs.ajouter(session, annee, "B a venir")
    for e in etabs.lister(session, annee):
        if e.nom == "A termine":
            etabs.modifier_periode(session, e, "2026-09-01", "2026-12-20", False)
        elif e.nom == "B a venir":
            etabs.modifier_periode(session, e, "2027-03-01", "", True)
    noms = [e.nom for e in etabs.lister(session, annee, AUJOURD_HUI)]
    assert noms == ["Lycée Exemple", "B a venir", "A termine"]


# --- Saisie -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("saisie", "groupes"),
    [
        ("", []),
        ("P1, P2", ["P1", "P2"]),
        ("P1;P2 ; ", ["P1", "P2"]),
        ("Groupe A, groupe a, Groupe B", ["Groupe A", "Groupe B"]),
    ],
)
def test_parser_groupes(saisie, groupes):
    assert etabs.parser_groupes(saisie) == groupes


def test_trop_de_groupes():
    with pytest.raises(ErreurSaisie, match="10 groupes"):
        etabs.parser_groupes(", ".join(f"G{i}" for i in range(11)))


def test_nom_d_etablissement_obligatoire_et_unique(session):
    annee = annee_active(session)
    with pytest.raises(ErreurSaisie, match="nom"):
        etabs.ajouter(session, annee, "   ")
    with pytest.raises(ErreurSaisie, match="existe déjà"):
        etabs.ajouter(session, annee, "lycée exemple")


def test_periode_fin_avant_debut_refusee(session):
    lycee = etabs.lister(session, annee_active(session))[0]
    with pytest.raises(ErreurSaisie, match="après la date de début"):
        etabs.modifier_periode(session, lycee, "2027-03-01", "2027-02-01", False)


def test_fin_inconnue_efface_la_date_de_fin(session):
    lycee = etabs.lister(session, annee_active(session))[0]
    etabs.modifier_periode(session, lycee, "2027-01-05", "2027-04-30", True)
    assert (lycee.date_debut, lycee.date_fin, lycee.fin_inconnue) == (date(2027, 1, 5), None, True)


def test_date_invalide(session):
    lycee = etabs.lister(session, annee_active(session))[0]
    with pytest.raises(ErreurSaisie, match="pas valide"):
        etabs.modifier_periode(session, lycee, "05/01/2027", "", False)


# --- Classes et groupes -------------------------------------------------------------


def test_modifier_les_groupes_garde_ceux_qui_restent(session):
    lycee = etabs.lister(session, annee_active(session))[0]
    classe = lycee.classes[0]
    g1 = next(g for g in classe.groupes if g.nom == "G1")
    identifiant_g1 = g1.id

    etabs.modifier_classe(session, classe, "1re A", "G3, G1", "B12, B14")

    assert [(g.nom, g.ordre) for g in classe.groupes] == [("G3", 0), ("G1", 1)]
    assert next(g for g in classe.groupes if g.nom == "G1").id == identifiant_g1
    assert session.exec(select(Groupe).where(Groupe.nom == "G2")).first() is None


def test_classe_sans_groupes(session):
    lycee = etabs.lister(session, annee_active(session))[0]
    classe = etabs.ajouter_classe(session, lycee, "BTS 1", "")
    assert classe.groupes == []
    assert etabs.texte_groupes(classe) == "classe entière, sans groupes"


def test_nom_de_classe_unique_dans_l_etablissement(session):
    lycee = etabs.lister(session, annee_active(session))[0]
    with pytest.raises(ErreurSaisie, match="existe déjà"):
        etabs.ajouter_classe(session, lycee, "1RE A")


def test_supprimer_un_etablissement_supprime_tout_ce_qui_en_depend(session):
    lycee = etabs.lister(session, annee_active(session))[0]
    etabs.modifier_contacts(session, lycee, {"ddfpt": "M. Exemple"})
    etabs.supprimer(session, lycee)
    for table in (Etablissement, Classe, Groupe, Contact):
        assert session.exec(select(table)).all() == []


# --- Contacts et résumé -------------------------------------------------------------


def test_contacts_par_role(session):
    lycee = etabs.lister(session, annee_active(session))[0]
    etabs.modifier_contacts(session, lycee, {"titulaire": "Mme Exemple, mail", "vie_scolaire": ""})
    etabs.modifier_contacts(session, lycee, {"titulaire": "Mme Exemple, autre mail"})
    contacts = etabs.contacts_par_role(lycee)
    assert contacts["titulaire"] == "Mme Exemple, autre mail"
    assert contacts["vie_scolaire"] == ""
    assert len(lycee.contacts) == 1


def test_resume(session):
    lycee = etabs.lister(session, annee_active(session))[0]
    etabs.ajouter_classe(session, lycee, "2de B", "G2, G3", "C01")
    assert etabs.resume(lycee) == {
        "classes": "1re A · 2de B",
        "groupes": "G1 · G2 · G3",
        "salles": "B12 · C01",
    }
