"""Lot 9 : analyse du titulaire, photo d'emploi du temps, rattachement, séance dans mon style (IA simulée)."""

import io
import json
import re
from types import SimpleNamespace

import docx
import pytest
from sqlmodel import Session, select

from profsuivi.modeles import Classe, Creneau, Fichier, Seance, SuiviActivite
from profsuivi.services import assistants, ia, methodologie, suivi
from profsuivi.services import referentiel as refs
from profsuivi.services.annee import annee_active
from profsuivi.services.etablissements import classes_de_l_annee, lister

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


@pytest.fixture
def faux_ia(app, monkeypatch):
    """Clé enregistrée ; chaque consigne reçoit la réponse préparée dans etat.reponses[nom]."""
    ia.enregistrer_cle(app.state.emplacements, "sk-ant-test-1234567890")
    etat = SimpleNamespace(envois=[], reponses={})

    def executer(cle, parametres):
        etat.envois.append(parametres)
        nom = next(n for n in etat.reponses if parametres["system"] == ia.consigne(n))
        texte = json.dumps(etat.reponses[nom])
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=texte)], model=ia.MODELE)

    monkeypatch.setattr(ia, "_executer", executer)
    return etat


@pytest.fixture
def classe(app):
    with Session(app.state.moteur) as session:
        classe = classes_de_l_annee(session, annee_active(session))[0]
        agora = refs.installer_fourni(session, "bac-pro-agora")
        refs.associer(session, classe, agora)
        return SimpleNamespace(id=classe.id, groupes=[g.id for g in classe.groupes], referentiel=agora.id)


def _activite(session, code):
    return next(a for a in suivi.activites(refs.par_identifiant(session, "bac-pro-agora")) if a.code == code)


# --- Ce que le titulaire a déjà fait ------------------------------------------------


def test_analyse_montree_puis_validee(client, app, faux_ia, classe):
    faux_ia.reponses["analyser_titulaire"] = {
        "activites": [
            {"code": "1.1", "statut": "fait", "evaluee": True, "extrait": "la prospection est finie et évaluée"},
            {"code": "2.1", "statut": "en_cours", "evaluee": False, "extrait": "on a commencé les stocks"},
            {"code": "9.9", "statut": "fait", "evaluee": False, "extrait": "?"},
        ],
        "remarque": "Le projet n'a pas pu être rattaché.",
    }
    texte = "La prospection est finie et évaluée. On a commencé les stocks."
    page = client.post("/referentiel/analyse", data={"classe": classe.id, "vue": "classe", "notes_titulaire": texte}).text
    assert "Ce que l'IA a compris" in page and "Rien n'est encore changé" in page
    assert "« la prospection est finie et évaluée »" in page and "9.9" in page and "Le projet n&#39;a pas pu être rattaché." in page
    envoye = faux_ia.envois[0]["messages"][0]["content"]
    assert texte in envoye and "Activité 1.1" in envoye and "Compétence" in envoye
    with Session(app.state.moteur) as session:
        assert session.exec(select(SuiviActivite)).all() == []  # rien d'appliqué avant validation
    valeurs = re.findall(r'name="appliquer" value="([^"]+)"', page)
    assert len(valeurs) == 2
    reponse = client.post("/referentiel/analyse/appliquer", data={"classe": classe.id, "vue": "classe", "appliquer": valeurs[:1]}, follow_redirects=False)
    assert reponse.status_code == 303 and "ok=suivi_mis_a_jour" in reponse.headers["location"]
    with Session(app.state.moteur) as session:
        lignes = session.exec(select(SuiviActivite)).all()
        assert {(l.groupe_id, l.statut, l.evaluee, l.source) for l in lignes} == {(g, suivi.FAIT_TITULAIRE, True, "analyse_ia") for g in classe.groupes}
        assert session.get(Classe, classe.id).notes_titulaire == texte  # le texte analysé est gardé


def test_analyse_d_un_fichier_et_d_une_photo(client, app, faux_ia, classe):
    faux_ia.reponses["analyser_titulaire"] = {"activites": [], "remarque": ""}
    document = docx.Document()
    document.add_paragraph("Mail du titulaire : le BC3 n'a pas été commencé.")
    flux = io.BytesIO()
    document.save(flux)
    page = client.post("/referentiel/analyse", data={"classe": classe.id}, files={"fichier": ("mail.docx", flux.getvalue())}).text
    assert "n'a reconnu aucune activité" in page
    assert "le BC3 n'a pas été commencé" in faux_ia.envois[-1]["messages"][0]["content"]
    with Session(app.state.moteur) as session:
        assert "--- mail.docx ---" in session.get(Classe, classe.id).notes_titulaire
    client.post("/referentiel/analyse", data={"classe": classe.id}, files={"fichier": ("cahier.png", PNG)})
    contenu = faux_ia.envois[-1]["messages"][0]["content"]
    assert contenu[0]["type"] == "image" and contenu[0]["source"]["media_type"] == "image/png"
    reponse = client.post("/referentiel/analyse", data={"classe": classe.id}, files={"fichier": ("photo.heic", b"x")})
    assert reponse.status_code == 400 and "JPEG ou PNG" in reponse.text


def test_analyse_sans_cle(client, classe):
    page = client.get(f"/referentiel?classe={classe.id}").text
    assert re.search(r"Analyser et mettre à jour", page) and "configure l'IA dans" in page
    reponse = client.post("/referentiel/analyse", data={"classe": classe.id, "notes_titulaire": "BC1 fini"})
    assert reponse.status_code == 400 and "Configure l&#39;IA" in reponse.text


# --- Photo de l'emploi du temps -----------------------------------------------------


def test_rapprocher_les_classes_lues(app):
    with Session(app.state.moteur) as session:
        lycee = lister(session, annee_active(session))[0]  # classe « 1re A », groupes G1 et G2
        classe = lycee.classes[0]
        g1, g2 = classe.groupes
        assert assistants.rapprocher(lycee, "1RE A", "G2") == f"g:{g2.id}"
        assert assistants.rapprocher(lycee, "1re a", "groupe G1") == f"g:{g1.id}"
        assert assistants.rapprocher(lycee, "1re A", "") == f"c:{classe.id}"
        assert assistants.rapprocher(lycee, "2NDE C", "G1") == ""


def test_photo_d_emploi_du_temps(client, app, faux_ia):
    faux_ia.reponses["lire_emploi_du_temps"] = {
        "creneaux": [
            {"jour": "mardi", "debut": "10h15", "fin": "12h15", "intitule": "Gestion", "classe": "1RE A", "groupe": "G2", "salle": "B12", "semaine": "AB"},
            {"jour": "lundi", "debut": "8h00", "fin": "9h55", "intitule": "Gestion", "classe": "1RE A", "groupe": "G1", "salle": "B14", "semaine": "AB"},
            {"jour": "lundi", "debut": "13h10", "fin": "15h05", "intitule": "Maths", "classe": "2NDE C", "groupe": "", "salle": "", "semaine": "AB"},
        ],
        "remarque": "Le vendredi est coupé.",
    }
    etab = re.search(r'name="etablissement" value="(\d+)"', client.get("/emploi-du-temps").text)[1]
    page = client.post("/emploi-du-temps/photo", data={"etablissement": etab}, files={"photo": ("edt.jpg", b"\xff\xd8\xff" + b"0" * 32)}).text
    assert "Créneaux lus sur la photo" in page and "Le vendredi est coupé." in page
    assert faux_ia.envois[0]["messages"][0]["content"][0]["source"]["media_type"] == "image/jpeg"
    # Lundi en premier ; les deux créneaux de 1re A cochés, celui de 2NDE C non.
    assert re.findall(r'name="l(\d)_garder" value="1"[^>]*?( checked)?>', page) == [("0", " checked"), ("1", ""), ("2", " checked")]
    donnees = {"etablissement": etab, "nombre": "3"}
    for i in range(3):
        for cle in ("pour", "jour", "debut", "fin", "intitule", "salle", "semaine"):
            trouve = re.search(rf'name="l{i}_{cle}"[^>]*value="([^"]*)"', page) or re.search(rf'name="l{i}_{cle}".*?<option value="([^"]*)" selected', page, re.S)
            donnees[f"l{i}_{cle}"] = trouve[1] if trouve else ""
    donnees["l0_garder"] = donnees["l2_garder"] = "1"
    donnees["l2_fin"] = "9h"  # avant le début : refusé, rien n'est enregistré
    reponse = client.post("/emploi-du-temps/photo/valider", data=donnees)
    assert reponse.status_code == 400 and "après l&#39;heure de début" in reponse.text
    with Session(app.state.moteur) as session:
        assert session.exec(select(Creneau)).all() == []
    donnees["l2_fin"] = "12h15"
    reponse = client.post("/emploi-du-temps/photo/valider", data=donnees, follow_redirects=False)
    assert reponse.status_code == 303
    with Session(app.state.moteur) as session:
        creneaux = sorted(session.exec(select(Creneau)).all(), key=lambda c: c.jour)
        assert [(c.jour, c.salle) for c in creneaux] == [(0, "B14"), (1, "B12")]


# --- Rattachement d'un cours --------------------------------------------------------


def test_rattachement_propose_puis_valide(client, app, faux_ia, classe):
    with Session(app.state.moteur) as session:
        activite = _activite(session, "2.1")
        codes = [c.code for c in activite.competences][:2]
        seance = Seance(numero=1, titre="Les stocks")
        session.add(seance)
        session.commit()
        session.add(Fichier(seance_id=seance.id, nom="stocks.docx", chemin="cours/x/stocks.docx", type="docx", texte_extrait="Fiche de stock et réapprovisionnement.", texte_lu=True))
        session.commit()
        ids = (seance.id, activite.id, [c.id for c in activite.competences if c.code in codes])
    faux_ia.reponses["rattacher_competences"] = {"activite": "2.1", "competences": codes, "justification": "Le cours traite du suivi des stocks."}
    page = client.post(f"/bibliotheque/seances/{ids[0]}/rattacher").text
    assert "Proposition de l'IA : activité 2.1" in page and "Le cours traite du suivi des stocks." in page
    assert f'<option value="{ids[1]}" selected' in page
    for competence_id in ids[2]:
        assert f'value="{competence_id}" checked' in page
    assert "Fiche de stock" in faux_ia.envois[0]["messages"][0]["content"]
    with Session(app.state.moteur) as session:
        assert session.get(Seance, ids[0]).activite_id is None  # rien d'enregistré avant validation


# --- Séance dans mon style ----------------------------------------------------------


def test_seance_dans_mon_style(client, app, faux_ia, classe):
    with Session(app.state.moteur) as session:
        modele = Seance(numero=1, titre="Ma séance modèle")
        session.add(modele)
        session.commit()
        session.add(Fichier(seance_id=modele.id, nom="modele.docx", chemin="cours/y/modele.docx", type="docx", texte_extrait="Accroche : une vidéo de 3 minutes.", texte_lu=True))
        methodologie.enregistrer(session, {"habitudes": "Toujours une accroche.", "supports": ["Fiche élève"], "etapes": [], "modeles": [modele.id]})
        activite_id = _activite(session, "1.1").id
        modele_id = modele.id
    faux_ia.reponses["seance_dans_mon_style"] = {"titre": "Prospecter de nouveaux clients", "duree_min": 120,
                                                 "fiche_prof": "# Déroulé\n\n- Accroche (10 min)", "fiche_eleve": "# Mission\n\n1. Lisez le document."}  # fmt: skip
    reponse = client.post("/bibliotheque/style", data={"mode": "nouvelle", "activite": activite_id, "consignes": "En îlots"}, follow_redirects=False)
    assert reponse.status_code == 303 and "ok=seance_style" in reponse.headers["location"]
    envoye = faux_ia.envois[0]["messages"][0]["content"]
    assert "Accroche : une vidéo de 3 minutes." in envoye and "Toujours une accroche." in envoye and "En îlots" in envoye
    with Session(app.state.moteur) as session:
        nouvelle = session.exec(select(Seance).where(Seance.titre == "Prospecter de nouveaux clients")).one()
        assert nouvelle.activite_id == activite_id and nouvelle.duree_min == 120
        noms = sorted(f.nom for f in nouvelle.fichiers)
        assert noms == ["Fiche prof · Prospecter de nouveaux clients.docx", "Fiche élève · Prospecter de nouveaux clients.docx"]
        assert all(f.texte_lu and f.texte_extrait for f in nouvelle.fichiers)
    # Refaire une séance existante : les fiches s'ajoutent, les anciens fichiers restent.
    client.post("/bibliotheque/style", data={"mode": "remplacer", "seance": modele_id, "activite": activite_id})
    with Session(app.state.moteur) as session:
        assert len(session.get(Seance, modele_id).fichiers) == 3
    reponse = client.post("/bibliotheque/style", data={"mode": "nouvelle", "activite": ""})
    assert reponse.status_code == 400 and "Choisis l&#39;activité" in reponse.text


def test_boutons_ia_sans_cle(client, classe):
    assert re.search(r'Générer la séance</button>', client.get("/bibliotheque/style").text)
    assert re.search(r'bouton--grand"\s+disabled', client.get("/bibliotheque/style").text)
    assert 'href="/bibliotheque/style"' in client.get("/bibliotheque/methodologie").text
