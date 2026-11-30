import io
import json
import zipfile
from pathlib import Path

import pytest
from sqlmodel import Session

from profsuivi import db
from profsuivi.services import reglages
from profsuivi.services.sauvegarde import (
    GARDER_AUTOMATIQUES,
    SauvegardeInvalide,
    creer_sauvegarde_auto,
    creer_sauvegarde_export,
    lister_sauvegardes,
    restaurer,
    verifier,
)


def _ecrire_profil(app, valeur):
    with Session(app.state.moteur) as session:
        reglages.ecrire(session, "profil", valeur)


def _lire_profil(app):
    with Session(app.state.moteur) as session:
        return reglages.lire(session, "profil")


def _zip(chemin: Path, contenus: dict[str, bytes | str]) -> Path:
    with zipfile.ZipFile(chemin, "w") as archive:
        for nom, contenu in contenus.items():
            archive.writestr(nom, contenu)
    return chemin


def _manifeste(**changements) -> str:
    valeurs = {"application": "ProfSuivi", "format": 1, "version": "0.1.0", "schema": db.revision_cible()}
    valeurs.update(changements)
    return json.dumps(valeurs)


# --- Export -----------------------------------------------------------------------


def test_export_contient_base_et_fichiers_sans_la_cle_api(app, client):
    emplacements = app.state.emplacements
    (emplacements.fichiers / "cours" / "Séance 1.docx").write_bytes(b"contenu")
    emplacements.secrets.write_text("ANTHROPIC_API_KEY=sk-ant-essai")

    reponse = client.post("/parametres/sauvegarde")

    assert reponse.status_code == 200
    assert reponse.headers["content-type"] == "application/zip"
    assert "attachment" in reponse.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(reponse.content)) as archive:
        noms = set(archive.namelist())
        manifeste = json.loads(archive.read("manifeste.json"))
        assert archive.read("fichiers/cours/Séance 1.docx") == b"contenu"
    assert {"manifeste.json", "profsuivi.db"} <= noms
    assert not any(".env" in nom or "sk-ant" in nom for nom in noms)
    assert manifeste["application"] == "ProfSuivi"
    assert manifeste["schema"] == db.revision_cible()


def test_export_ne_laisse_pas_de_fichier_temporaire(app, client):
    client.post("/parametres/sauvegarde")
    assert list(app.state.emplacements.temporaire.iterdir()) == []


def test_sauvegarde_exportee_est_valide(app):
    assert verifier(creer_sauvegarde_export(app.state.emplacements))["application"] == "ProfSuivi"


# --- Aller-retour -----------------------------------------------------------------


def test_restauration_remet_les_donnees_d_origine(app, client):
    emplacements = app.state.emplacements
    cours = emplacements.fichiers / "cours"
    _ecrire_profil(app, {"nom": "Avant"})
    (cours / "a.txt").write_text("A")
    sauvegarde = client.post("/parametres/sauvegarde").content

    _ecrire_profil(app, {"nom": "Après"})
    (cours / "a.txt").unlink()
    (cours / "b.txt").write_text("B")

    reponse = client.post(
        "/parametres/restaurer",
        files={"fichier": ("sauvegarde.zip", sauvegarde, "application/zip")},
        data={"confirmation": "1"},
        follow_redirects=False,
    )

    assert reponse.status_code == 303
    assert _lire_profil(app) == {"nom": "Avant"}
    assert (cours / "a.txt").read_text() == "A"
    assert not (cours / "b.txt").exists()
    assert (emplacements.fichiers / "generes").is_dir()
    page = client.get(reponse.headers["location"])
    assert "Sauvegarde restaurée" in page.text


def test_restauration_garde_une_copie_des_donnees_remplacees(app):
    emplacements = app.state.emplacements
    _ecrire_profil(app, {"nom": "Avant"})
    sauvegarde = creer_sauvegarde_export(emplacements)
    _ecrire_profil(app, {"nom": "Après"})

    resultat = restaurer(emplacements, sauvegarde, app.state.moteur)
    app.state.moteur = resultat.moteur
    assert _lire_profil(app) == {"nom": "Avant"}

    # La copie automatique contient l'état « Après » : on peut revenir en arrière.
    resultat = restaurer(emplacements, resultat.sauvegarde_auto, app.state.moteur)
    app.state.moteur = resultat.moteur
    assert _lire_profil(app) == {"nom": "Après"}


# --- Fichiers refusés -------------------------------------------------------------


@pytest.mark.parametrize(
    ("contenus", "message"),
    [
        ({"autre.txt": "x"}, "pas de manifeste"),
        ({"manifeste.json": _manifeste(), "profsuivi.db": "", "../evil.txt": "x"}, "élément inattendu"),
        ({"manifeste.json": _manifeste(), "profsuivi.db": "", "/etc/evil": "x"}, "élément inattendu"),
        ({"manifeste.json": _manifeste(application="Autre")}, "pas une sauvegarde ProfSuivi"),
        ({"manifeste.json": "{pas du json"}, "illisible"),
        ({"manifeste.json": _manifeste(format=99), "profsuivi.db": ""}, "format"),
        ({"manifeste.json": _manifeste(schema="9999"), "profsuivi.db": ""}, "plus récente"),
        ({"manifeste.json": _manifeste()}, "pas de base de données"),
    ],
)
def test_fichiers_invalides_refuses(tmp_path, contenus, message):
    with pytest.raises(SauvegardeInvalide, match=message):
        verifier(_zip(tmp_path / "s.zip", contenus))


def test_fichier_qui_n_est_pas_un_zip(tmp_path):
    chemin = tmp_path / "s.zip"
    chemin.write_text("bonjour")
    with pytest.raises(SauvegardeInvalide, match="pas un fichier .zip"):
        verifier(chemin)


def test_base_abimee_refusee_sans_rien_modifier(app, tmp_path):
    emplacements = app.state.emplacements
    _ecrire_profil(app, {"nom": "Intact"})
    chemin = _zip(tmp_path / "s.zip", {"manifeste.json": _manifeste(), "profsuivi.db": b"pas une base"})

    with pytest.raises(SauvegardeInvalide, match="abîmée"):
        restaurer(emplacements, chemin, app.state.moteur)

    assert _lire_profil(app) == {"nom": "Intact"}
    assert lister_sauvegardes(emplacements) == []


def test_restauration_sans_confirmation_refusee(app, client):
    sauvegarde = client.post("/parametres/sauvegarde").content
    reponse = client.post(
        "/parametres/restaurer", files={"fichier": ("s.zip", sauvegarde, "application/zip")}
    )
    assert reponse.status_code == 400
    assert "Coche la case de confirmation" in reponse.text


def test_restauration_d_un_mauvais_fichier_affiche_l_erreur(app, client):
    _ecrire_profil(app, {"nom": "Intact"})
    reponse = client.post(
        "/parametres/restaurer",
        files={"fichier": ("photo.zip", b"pas un zip", "application/zip")},
        data={"confirmation": "1"},
    )
    assert reponse.status_code == 400
    assert "Restauration impossible" in reponse.text
    assert _lire_profil(app) == {"nom": "Intact"}


# --- Sauvegardes automatiques -----------------------------------------------------


def test_seules_les_sauvegardes_automatiques_recentes_sont_gardees(app):
    emplacements = app.state.emplacements
    for _ in range(GARDER_AUTOMATIQUES + 3):
        creer_sauvegarde_auto(emplacements, "avant-restauration")
    assert len(lister_sauvegardes(emplacements)) == GARDER_AUTOMATIQUES


def test_sauvegardes_automatiques_listees_et_telechargeables(app, client):
    chemin = creer_sauvegarde_auto(app.state.emplacements, "avant-mise-a-jour")
    page = client.get("/parametres").text
    assert "Avant une mise à jour" in page

    reponse = client.get(f"/parametres/sauvegardes/{chemin.name}")
    assert reponse.status_code == 200
    assert reponse.content == chemin.read_bytes()


def test_telechargement_d_un_fichier_inconnu_refuse(client):
    assert client.get("/parametres/sauvegardes/profsuivi.db").status_code == 404


def test_ouvrir_le_dossier_de_donnees(app, client, monkeypatch):
    ouverts = []
    monkeypatch.setattr("profsuivi.routes.parametres.ouvrir_dans_explorateur", ouverts.append)
    reponse = client.post("/parametres/ouvrir-dossier", follow_redirects=False)
    assert reponse.status_code == 303
    assert ouverts == [app.state.emplacements.racine]
