import pytest

from profsuivi.services.suivi import (
    A_FAIRE,
    EN_COURS,
    FAIT_MOI,
    FAIT_TITULAIRE,
    SUIVANT,
    Etat,
    compter,
    etat_classe_entiere,
)


@pytest.mark.parametrize(
    ("groupes", "attendu"),
    [
        ([], A_FAIRE),
        ([A_FAIRE, A_FAIRE], A_FAIRE),
        ([EN_COURS, A_FAIRE], EN_COURS),
        ([FAIT_MOI, A_FAIRE], EN_COURS),
        ([FAIT_MOI, EN_COURS], EN_COURS),
        ([FAIT_MOI, FAIT_MOI], FAIT_MOI),
        ([FAIT_TITULAIRE, FAIT_MOI], FAIT_MOI),
        ([FAIT_TITULAIRE, FAIT_TITULAIRE], FAIT_TITULAIRE),
    ],
)
def test_classe_entiere_faite_seulement_si_tous_les_groupes_le_sont(groupes, attendu):
    assert etat_classe_entiere([Etat(s, False) for s in groupes]).statut == attendu


def test_classe_entiere_evaluee_seulement_si_tous_les_groupes_le_sont():
    assert etat_classe_entiere([Etat(FAIT_MOI, True), Etat(FAIT_MOI, False)]).evaluee is False
    assert etat_classe_entiere([Etat(FAIT_MOI, True), Etat(FAIT_MOI, True)]).evaluee is True


def test_le_cycle_passe_par_tous_les_statuts():
    statut, vus = A_FAIRE, []
    for _ in range(4):
        vus.append(statut)
        statut = SUIVANT[statut]
    assert vus == [A_FAIRE, EN_COURS, FAIT_MOI, FAIT_TITULAIRE] and statut == A_FAIRE


def test_compteurs_et_pourcentages():
    etats = [Etat(FAIT_TITULAIRE, True), Etat(FAIT_TITULAIRE, False), Etat(FAIT_MOI, True), Etat(EN_COURS, False)] + [Etat(A_FAIRE, False)] * 4
    c = compter(etats)
    assert (c.total, c.fait_titulaire, c.fait_moi, c.en_cours, c.a_faire, c.evaluees) == (8, 2, 1, 1, 4, 2)
    assert (c.pct_titulaire, c.pct_moi, c.pct_fait) == (25.0, 12.5, 37.5)


def test_compteurs_sans_activite():
    c = compter([])
    assert (c.total, c.pct_fait) == (0, 0.0)
