import io

import pytest
from sqlmodel import select

from profsuivi.modeles import Activite, Fichier, Seance
from profsuivi.services import bibliotheque as biblio
from profsuivi.services import methodologie as methodo
from profsuivi.services import referentiel as refs
from profsuivi.services.annee import annee_active
from profsuivi.services.erreurs import ErreurSaisie
from profsuivi.services.etablissements import classes_de_l_annee

from . import fichiers_exemples as ex


def _activite(session, code="2.2") -> Activite:
    referentiel = refs.installer_fourni(session, "bac-pro-agora")
    return next(a for b in referentiel.blocs for a in b.activites if a.code == code)


def _importer(session, app, fichiers, **options):
    reglages = {"activite_id": None, "dossier": None, "une_seance_par_fichier": True, "duree_min": 120} | options
    return biblio.importer(
        session, app.state.emplacements, [(nom, io.BytesIO(contenu)) for nom, contenu in fichiers], **reglages
    )


# --- Texte ----------------------------------------------------------------------------


def test_normaliser():
    assert biblio.normaliser("Écrits PROFESSIONNELS : la Trésorerie") == "ecrits professionnels : la tresorerie"


@pytest.mark.parametrize(
    ("nom", "attendu"),
    [("cours.docx", "cours.docx"), ("../../etc/passwd", "passwd"), ("C:\\Users\\x\\a:b.pdf", "a_b.pdf"), ("", "fichier"), ("  .  ", "fichier")],
)
def test_nom_sain(nom, attendu):
    assert biblio.nom_sain(nom) == attendu


@pytest.mark.parametrize(
    ("nom", "contenu", "attendu"),
    [
        ("a.docx", ex.docx("La trésorerie de l'entreprise"), "La trésorerie de l'entreprise"),
        ("a.pptx", ex.pptx("Le bulletin de paie", notes="Notes du prof"), "Le bulletin de paie"),
        ("a.pdf", ex.pdf("Etat de rapprochement bancaire"), "Etat de rapprochement bancaire"),
        ("a.txt", "Texte simple".encode(), "Texte simple"),
    ],
)
def test_extraire_le_texte(tmp_path, nom, contenu, attendu):
    chemin = tmp_path / nom
    chemin.write_bytes(contenu)
    texte, lu = biblio.extraire_texte(chemin, biblio.type_de(nom))
    assert lu and attendu in texte


def test_fichier_abime_garde_mais_non_lu(tmp_path):
    chemin = tmp_path / "abime.docx"
    chemin.write_bytes(b"pas un vrai docx")
    assert biblio.extraire_texte(chemin, "docx") == ("", False)


def test_texte_des_notes_et_tableaux(tmp_path):
    chemin = tmp_path / "a.pptx"
    chemin.write_bytes(ex.pptx("Titre", notes="Penser au corrigé"))
    assert "Penser au corrigé" in biblio.extraire_texte(chemin, "pptx")[0]
    chemin = tmp_path / "a.docx"
    chemin.write_bytes(ex.docx("x"))
    assert "Cellule | de tableau" in biblio.extraire_texte(chemin, "docx")[0]


# --- Import -------------------------------------------------------------------------


def test_une_seance_par_fichier_numerotees_a_la_suite(session, app):
    activite = _activite(session)
    dossier = biblio.creer_dossier(session, "Dossier 12", "La trésorerie", activite.id)
    premieres = _importer(session, app, [("S1 cours.docx", ex.docx("a")), ("S2 exercices.pdf", ex.pdf("b"))], dossier=dossier)
    assert [(s.numero, s.titre, s.activite_id) for s in premieres] == [(1, "S1 cours", activite.id), (2, "S2 exercices", activite.id)]
    suivantes = _importer(session, app, [("S3.pptx", ex.pptx("c"))], dossier=dossier)
    assert suivantes[0].numero == 3
    assert dossier.numero == "12"  # « Dossier » retiré du numéro


def test_tous_les_fichiers_dans_une_seance(session, app):
    seances = _importer(
        session, app, [("fiche.docx", ex.docx("a")), ("diapo.pptx", ex.pptx("b"))], une_seance_par_fichier=False, titre="Le bilan"
    )
    assert len(seances) == 1 and seances[0].titre == "Le bilan"
    assert sorted(f.nom for f in seances[0].fichiers) == ["diapo.pptx", "fiche.docx"]


def test_fichiers_copies_dans_le_dossier_de_donnees(session, app):
    seance = _importer(session, app, [("cours.docx", ex.docx("a"))])[0]
    fichier = seance.fichiers[0]
    chemin = biblio.chemin_absolu(app.state.emplacements, fichier)
    assert chemin.is_file() and chemin.parent.parent == app.state.emplacements.fichiers / "cours"
    assert fichier.texte_lu and fichier.taille == chemin.stat().st_size


def test_type_refuse_avant_toute_copie(session, app):
    with pytest.raises(ErreurSaisie, match="pas pris en charge"):
        _importer(session, app, [("ok.docx", ex.docx("a")), ("virus.exe", b"MZ")])
    assert session.exec(select(Seance)).all() == []
    assert list((app.state.emplacements.fichiers / "cours").iterdir()) == []


def test_duree_hors_limites(session, app):
    with pytest.raises(ErreurSaisie, match="durée"):
        _importer(session, app, [("a.docx", ex.docx("a"))], duree_min=0)


def test_supprimer_une_seance_efface_ses_fichiers(session, app):
    seance = _importer(session, app, [("a.docx", ex.docx("a"))])[0]
    chemin = biblio.chemin_absolu(app.state.emplacements, seance.fichiers[0])
    biblio.supprimer_seance(session, app.state.emplacements, seance)
    assert not chemin.exists() and session.exec(select(Fichier)).all() == []


def test_dossiers(session):
    dossier = biblio.creer_dossier(session, "12", "", None)
    with pytest.raises(ErreurSaisie, match="existe déjà"):
        biblio.creer_dossier(session, "Dossier 12", "", None)
    with pytest.raises(ErreurSaisie, match="numéro ou l'intitulé"):
        biblio.creer_dossier(session, "", " ", None)
    assert biblio.libelle_dossier(dossier) == "Dossier 12"
    assert biblio.libelle_dossier(None) == "Sans dossier"


def test_un_dossier_non_vide_ne_se_supprime_pas(session, app):
    dossier = biblio.creer_dossier(session, "12", "", None)
    _importer(session, app, [("a.docx", ex.docx("a"))], dossier=dossier)
    with pytest.raises(ErreurSaisie, match="contient encore"):
        biblio.supprimer_dossier(session, dossier)


# --- Recherche ----------------------------------------------------------------------


def test_recherche_sans_accents_et_avec_tous_les_mots(session, app):
    activite = _activite(session, "2.2")
    _importer(session, app, [("tresorerie.docx", ex.docx("Le budget de trésorerie mensuel"))], activite_id=activite.id)
    _importer(session, app, [("paie.pdf", ex.pdf("Le bulletin de paie"))], activite_id=_activite(session, "3.2").id)

    def titres(texte):
        return [r.seance.titre for g in biblio.rechercher(session, texte) for d in g.dossiers for r in d.resultats]

    assert titres("TRESORERIE") == ["tresorerie"]
    assert titres("budget mensuel") == ["tresorerie"]
    assert titres("budget paie") == []
    assert titres("BC3") == ["paie"]
    assert titres("") == ["tresorerie", "paie"]  # rangées dans l'ordre du référentiel
    resultat = biblio.rechercher(session, "mensuel")[0].dossiers[0].resultats[0]
    assert "trésorerie mensuel" in resultat.extrait


def test_cours_par_activite_et_durees(session, app):
    activite = _activite(session)
    _importer(session, app, [("a.docx", ex.docx("a")), ("b.docx", ex.docx("b"))], activite_id=activite.id, duree_min=90)
    assert biblio.seances_par_activite(session) == {activite.id: 2}
    assert biblio.duree_par_activite(session) == {activite.id: 180}


# --- Statuts par groupe -------------------------------------------------------------


def test_statut_d_une_seance_par_groupe(session, app):
    activite = _activite(session)
    classe = classes_de_l_annee(session, annee_active(session))[0]
    refs.associer(session, classe, session.get(refs.Referentiel, activite.bloc.referentiel_id))
    seance = _importer(session, app, [("a.docx", ex.docx("a"))], activite_id=activite.id)[0]
    cibles = biblio.cibles(session, annee_active(session), seance)
    assert [c.libelle for c in cibles] == ["G1", "G2"]
    g1 = cibles[0].groupe.id
    assert biblio.faire_avancer(session, seance, classe.id, g1) == biblio.EN_COURS
    assert biblio.faire_avancer(session, seance, classe.id, g1) == biblio.FAITE
    assert biblio.statuts(session, seance) == {(classe.id, g1): biblio.FAITE}
    assert biblio.faire_avancer(session, seance, classe.id, g1) == biblio.A_FAIRE


# --- Méthodologie -------------------------------------------------------------------


def test_methodologie_ignore_les_lignes_vides_et_verifie_les_durees():
    donnees = methodo.preparer("Habitudes", ["Fiche élève", "Inconnu"], [("Accroche", "10", ""), ("", "", ""), ("Synthèse", "15,0", "Trace écrite")], [3, 3, 4, 5, 6])
    assert [e["titre"] for e in donnees["etapes"]] == ["Accroche", "Synthèse"]
    assert donnees["supports"] == ["Fiche élève"] and donnees["modeles"] == [3, 4, 5]
    with pytest.raises(ErreurSaisie, match="titre"):
        methodo.preparer("", [], [("", "10", "sans titre")], [])
    with pytest.raises(ErreurSaisie, match="minutes"):
        methodo.preparer("", [], [("A", "dix", "")], [])


def test_methodologie_reordonner():
    etapes = [{"titre": t} for t in "ABC"]
    assert [e["titre"] for e in methodo.appliquer_action(etapes, "monter:2")] == ["A", "C", "B"]
    assert [e["titre"] for e in methodo.appliquer_action(etapes, "descendre:0")] == ["B", "A", "C"]
    assert [e["titre"] for e in methodo.appliquer_action(etapes, "supprimer:1")] == ["A", "C"]
    assert methodo.appliquer_action(etapes, "monter:0") == etapes
    assert methodo.appliquer_action(etapes, "supprimer:9") == etapes
