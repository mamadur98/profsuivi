"""Lot 12 : mises à jour, scripts d'installation, Paramètres complets, import d'un référentiel PDF."""

import json
import re
import subprocess
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from profsuivi import __main__ as lanceur
from profsuivi import __version__
from profsuivi.config import racine_du_code
from profsuivi.services import ia, mise_a_jour
from profsuivi.services import referentiel as refs

RACINE = racine_du_code()


def test_comparer_les_versions():
    assert mise_a_jour.lire_version("v1.2.10") == (1, 2, 10)
    assert mise_a_jour.plus_recente("1.0.1", "1.0.0") and mise_a_jour.plus_recente("v2.0.0", "1.9.9")
    assert not mise_a_jour.plus_recente("1.0.0", "1.0.0") and not mise_a_jour.plus_recente("0.9.0", "1.0.0")


def test_depot_lu_dans_la_variable(monkeypatch):
    monkeypatch.setenv(mise_a_jour.VARIABLE_DEPOT, "un-compte/profsuivi")
    assert mise_a_jour.depot() == "un-compte/profsuivi"
    monkeypatch.setenv(mise_a_jour.VARIABLE_DEPOT, "https://exemple/pas un dépôt")
    assert mise_a_jour.depot() == ""


def test_copie_de_developpement_pas_de_mise_a_jour_automatique(app, monkeypatch):
    monkeypatch.delenv(mise_a_jour.VARIABLE_DEPOT, raising=False)
    assert mise_a_jour.dossier_installation() is None  # le dépôt Git n'a pas le marqueur d'installation
    with pytest.raises(mise_a_jour.ErreurMiseAJour, match="aucun dépôt"):
        mise_a_jour.derniere_version()
    with pytest.raises(mise_a_jour.ErreurMiseAJour, match="développement"):
        mise_a_jour.installer(app.state.emplacements, mise_a_jour.Version("99.0.0", "https://exemple/archive.zip"))


def test_derniere_version(monkeypatch):
    monkeypatch.setattr(mise_a_jour, "_lire_json", lambda url: {"tag_name": "v1.4.0", "zipball_url": "https://api.github.com/x.zip", "body": "Nouveautés"})
    version = mise_a_jour.derniere_version("un-compte/profsuivi")
    assert (version.numero, version.notes) == ("1.4.0", "Nouveautés")


def test_remplacer_le_code_garde_l_environnement(tmp_path):
    installation, source = tmp_path / "ProfSuivi", tmp_path / "nouvelle"
    for dossier in (installation / ".venv", installation / "src" / "ancien", source / "src" / "profsuivi"):
        dossier.mkdir(parents=True)
    (installation / mise_a_jour.MARQUEUR).write_text('{"depot": "un-compte/profsuivi"}')
    (installation / ".venv" / "garde").write_text("x")
    (installation / "src" / "ancien" / "vieux.py").write_text("x")
    (source / "pyproject.toml").write_text("[project]")
    (source / "src" / "profsuivi" / "nouveau.py").write_text("x")
    mise_a_jour.remplacer_le_code(source, installation)
    assert (installation / ".venv" / "garde").exists() and (installation / mise_a_jour.MARQUEUR).exists()
    assert (installation / "src" / "profsuivi" / "nouveau.py").exists() and not (installation / "src" / "ancien").exists()


def test_archive_dangereuse_refusee(tmp_path):
    archive = tmp_path / "piege.zip"
    with zipfile.ZipFile(archive, "w") as zip_:
        zip_.writestr("../../evasion.txt", "x")
    with pytest.raises(mise_a_jour.ErreurMiseAJour):
        mise_a_jour._extraire(archive, tmp_path / "contenu")


def test_commandes_version_et_update(capsys, monkeypatch):
    assert lanceur.main(["version"]) == 0 and __version__ in capsys.readouterr().out
    monkeypatch.delenv(mise_a_jour.VARIABLE_DEPOT, raising=False)
    assert lanceur.main(["update"]) == 1 and "Mise à jour impossible" in capsys.readouterr().err


@pytest.mark.parametrize("script", ["install.sh", "uninstall.sh"])
def test_scripts_shell_valides(script):
    chemin = RACINE / script
    assert subprocess.run(["bash", "-n", str(chemin)], capture_output=True).returncode == 0
    texte = chemin.read_text(encoding="utf-8")
    assert texte.rstrip().endswith('main "$@"')  # tout est lu avant de s'exécuter (le script peut se supprimer)


@pytest.mark.parametrize("script", ["install.sh", "install.ps1", "uninstall.sh", "uninstall.ps1"])
def test_scripts_sans_risque_pour_les_donnees(script):
    texte = (RACINE / script).read_text(encoding="utf-8")
    assert "ProfSuivi-donnees" in texte
    # Les données ne sont supprimées que dans les scripts de désinstallation, après une question.
    supprime_donnees = re.search(r"(rm -rf|Remove-Item) \"?\$\{?[Dd]onnees", texte)
    assert bool(supprime_donnees) == script.startswith("uninstall")
    if script.startswith("install"):
        assert ".venv" in texte and ".profsuivi-installation" in texte  # mise à jour : l'environnement et le marqueur sont gardés


def test_le_depot_publie_est_renseigne():
    for script in ("install.sh", "install.ps1"):
        assert "mamadur98/profsuivi" in (RACINE / script).read_text(encoding="utf-8")


def test_install_sans_depot_publie_s_arrete():
    env = {"PATH": "/usr/bin:/bin", "HOME": "/tmp/inexistant", "PROFSUIVI_DEPOT": "COMPTE_GITHUB/profsuivi"}
    resultat = subprocess.run(["bash", str(RACINE / "install.sh")], capture_output=True, text=True, env=env)
    assert resultat.returncode != 0 and "pas encore relié au dépôt" in resultat.stderr


# --- Paramètres ---------------------------------------------------------------------


def test_zone_et_vocabulaire(client):
    client.post("/parametres/zone", data={"zone": "B"})
    client.post("/parametres/vocabulaire", data={"bloc": "pôle", "activite": "situation", "dossier": ""})
    page = client.get("/parametres").text
    assert 'value="B" selected' in page and 'value="Pôle"' in page and 'value="Situation"' in page and 'value="Dossier"' in page
    tableau = client.get("/").text
    assert "Situations terminées" in tableau


def test_mises_a_jour_dans_les_parametres(client, monkeypatch):
    monkeypatch.delenv(mise_a_jour.VARIABLE_DEPOT, raising=False)
    page = client.get("/parametres").text
    assert "Version et mises à jour" in page and "Vérifier les mises à jour" not in page
    monkeypatch.setenv(mise_a_jour.VARIABLE_DEPOT, "un-compte/profsuivi")
    monkeypatch.setattr(mise_a_jour, "_lire_json", lambda url: {"tag_name": "v99.0.0", "zipball_url": "https://api.github.com/x.zip"})
    page = client.post("/parametres/mise-a-jour/verifier").text
    assert "La version 99.0.0 est disponible." in page and "Installer la version 99.0.0" in page
    reponse = client.post("/parametres/mise-a-jour/installer")
    assert reponse.status_code == 400 and "copie de développement" in reponse.text


# --- Référentiel depuis son PDF ------------------------------------------------------


def test_referentiel_depuis_un_pdf(client, app, monkeypatch):
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    pdf.multi_cell(0, 6, "Bloc 1 - Accueillir. Activite 1.1 - Accueil physique. Competence 1.1.1 - Saluer le client.")
    contenu = bytes(pdf.output())
    ia.enregistrer_cle(app.state.emplacements, "sk-ant-test-1234567890")
    proposition = {"identifiant": "cap-exemple", "nom": "CAP Exemple", "intitule": "CAP Exemple de test", "niveau": "CAP",
                   "blocs": [{"code": "BC1", "intitule": "Accueillir", "activites": [{"code": "1.1", "intitule": "Accueil physique",
                              "competences": [{"code": "1.1.1", "intitule": "Saluer le client", "indicateurs": ""}]}]}]}  # fmt: skip
    envois = []

    def executer(cle, parametres):
        envois.append(parametres)
        return SimpleNamespace(stop_reason="end_turn", model=ia.MODELE, content=[SimpleNamespace(type="text", text=json.dumps(proposition))])

    monkeypatch.setattr(ia, "_executer", executer)
    page = client.post("/referentiel/gestion/importer-pdf", files={"fichier": ("referentiel.pdf", contenu)}).text
    assert "Relire le référentiel avant de l&#39;installer" in page or "Relire le référentiel avant de l'installer" in page
    assert "1 bloc(s), 1 activité(s) et 1 compétence(s)" in page and "Accueil physique" in envois[0]["messages"][0]["content"]
    texte = re.search(r'<textarea name="texte"[^>]*>(.*?)</textarea>', page, re.S)[1]
    import html

    reponse = client.post("/referentiel/gestion/importer-texte", data={"texte": html.unescape(texte).replace("Saluer le client", "Saluer et accueillir le client")}, follow_redirects=False)
    assert reponse.status_code == 303
    from sqlmodel import Session

    with Session(app.state.moteur) as session:
        installe = refs.par_identifiant(session, "cap-exemple")
        assert installe is not None and installe.blocs[0].activites[0].competences[0].intitule == "Saluer et accueillir le client"
    reponse = client.post("/referentiel/gestion/importer-texte", data={"texte": "{ pas du json"})
    assert reponse.status_code == 400 and "Référentiel incorrect" in reponse.text


def test_import_pdf_refuse_un_autre_fichier(client, app):
    ia.enregistrer_cle(app.state.emplacements, "sk-ant-test-1234567890")
    page = client.post("/referentiel/gestion/importer-pdf", files={"fichier": ("referentiel.docx", b"x")}).text
    assert "Choisis le PDF du référentiel officiel." in page


def test_connexions_avec_les_certificats_du_systeme():
    """Toute connexion HTTPS passe par services/reseau.py (certificats du système, via truststore) :
    le Python installé chez un collègue n'a pas toujours sa propre liste de certificats."""
    import ssl

    from profsuivi.services import reseau

    assert reseau.contexte_ssl().verify_mode == ssl.CERT_REQUIRED
    for fichier in (RACINE / "src" / "profsuivi").rglob("*.py"):
        if fichier.name != "reseau.py":
            assert "urlopen(" not in fichier.read_text(encoding="utf-8"), fichier
