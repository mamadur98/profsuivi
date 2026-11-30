import json

import pytest
from sqlmodel import select

from profsuivi.modeles import Activite, Classe, Competence, SuiviActivite
from profsuivi.services import referentiel as refs
from profsuivi.services import suivi
from profsuivi.services.annee import annee_active
from profsuivi.services.etablissements import classes_de_l_annee


def _minimal(**changements):
    donnees = {
        "format": "profsuivi-referentiel",
        "version_format": 1,
        "identifiant": "bts-exemple",
        "nom": "BTS Exemple",
        "blocs": [
            {
                "code": "B1",
                "intitule": "Bloc un",
                "activites": [{"code": "1.1", "intitule": "Activité", "competences": [{"code": "1.1.1", "intitule": "C"}]}],
            }
        ],
    }
    donnees.update(changements)
    return donnees


def test_le_referentiel_agora_fourni_est_valide():
    agora = refs.fourni("bac-pro-agora")
    donnees = refs.lire(agora.chemin.read_bytes())
    assert [b["code"] for b in donnees["blocs"]] == ["BC1", "BC2", "BC3"]
    activites = [a for b in donnees["blocs"] for a in b["activites"]]
    assert [a["code"] for a in activites] == ["1.1", "1.2", "1.3", "2.1", "2.2", "2.3", "3.1", "3.2", "3.3"]
    assert [sum(len(a["competences"]) for a in b["activites"]) for b in donnees["blocs"]] == [12, 13, 12]
    assert donnees["blocs"][1]["epreuve"]["code"] == "E2"


def test_aucune_donnee_personnelle_dans_le_referentiel_fourni():
    texte = refs.fourni("bac-pro-agora").chemin.read_text(encoding="utf-8")
    for interdit in ("Nos dossiers", "D10", "D16"):
        assert interdit not in texte


@pytest.mark.parametrize(
    ("changements", "message"),
    [
        ({"format": "autre"}, "pas un référentiel ProfSuivi"),
        ({"version_format": 2}, "version du format"),
        ({"identifiant": "Avec Espaces"}, "minuscules"),
        ({"nom": ""}, "« nom » est obligatoire"),
        ({"blocs": []}, "liste non vide"),
        ({"blocs": [{"code": "B1", "intitule": "x", "activites": []}]}, "liste non vide"),
        (
            {"blocs": [
                {"code": "B1", "intitule": "x", "activites": [{"code": "1.1", "intitule": "a", "competences": []}]},
                {"code": "B2", "intitule": "y", "activites": [{"code": "1.1", "intitule": "b", "competences": []}]},
            ]},
            "apparaît deux fois",
        ),
    ],
)
def test_referentiels_invalides(changements, message):
    with pytest.raises(refs.ReferentielInvalide, match=message):
        refs.valider(_minimal(**changements))


def test_fichier_pas_json():
    with pytest.raises(refs.ReferentielInvalide, match="JSON"):
        refs.lire(b"\x00pas du json")


def test_installer_puis_exporter_redonne_le_meme_referentiel(session):
    donnees = refs.lire(refs.fourni("bac-pro-agora").chemin.read_bytes())
    installe = refs.installer(session, donnees)
    assert refs.compter(installe) == {"blocs": 3, "activites": 9, "competences": 37}
    assert refs.valider(json.loads(json.dumps(refs.exporter(installe)))) == donnees


def test_un_referentiel_ne_s_installe_qu_une_fois(session):
    refs.installer(session, refs.valider(_minimal()))
    with pytest.raises(refs.ReferentielInvalide, match="déjà installé"):
        refs.installer(session, refs.valider(_minimal()))


def test_supprimer_un_referentiel(session):
    referentiel = refs.installer_fourni(session, "bac-pro-agora")
    classe = classes_de_l_annee(session, annee_active(session))[0]
    refs.associer(session, classe, referentiel)
    suivi.definir(session, classe, suivi.activites(referentiel)[0], suivi.VUE_CLASSE, statut=suivi.EN_COURS)

    refs.supprimer(session, referentiel)

    assert session.get(Classe, classe.id).referentiel_id is None
    for table in (Activite, Competence, SuiviActivite):
        assert session.exec(select(table)).all() == []
