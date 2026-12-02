"""Lot 8 : générateur de documents et banque d'entreprises (l'IA est simulée)."""

import json
import re
from types import SimpleNamespace

import docx
import pytest
from pypdf import PdfReader
from sqlmodel import Session, select

from profsuivi.modeles import DocumentGenere, Dossier, Entreprise, Fichier, Seance
from profsuivi.services import entreprises as banque
from profsuivi.services import generateur as gen
from profsuivi.services import ia, suivi
from profsuivi.services import referentiel as refs
from profsuivi.services.erreurs import ErreurSaisie


def reponse_ia(**champs):
    donnees = {
        "titre": "Contrôle · Les stocks", "sujet": "# Contrôle\n\n**Mission 1** : calculez le stock moyen.",
        "sujet_b": "", "version_adaptee": "", "corrige": "## Corrigé\n\nStock moyen = 100.",
        "entreprise": {"nom": "", "secteur": "", "activite": "", "themes": "", "donnees_fictives": ""},
    }  # fmt: skip
    donnees.update(champs)
    return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(type="text", text=json.dumps(donnees))], model=ia.MODELE)


@pytest.fixture
def faux_ia(app, monkeypatch):
    """Clé enregistrée et API simulée : renvoie la réponse préparée et garde les demandes envoyées."""
    ia.enregistrer_cle(app.state.emplacements, "sk-ant-test-1234567890")
    etat = SimpleNamespace(envois=[], reponse=reponse_ia())

    def executer(cle, parametres):
        etat.envois.append(parametres)
        return etat.reponse

    monkeypatch.setattr(ia, "_executer", executer)
    return etat


@pytest.fixture
def cours(session):
    """Le référentiel AGOrA, l'activité 2.1, un dossier et une séance avec le texte d'un cours."""
    agora = refs.installer_fourni(session, "bac-pro-agora")
    activite = suivi.activites(agora)[3]
    dossier = Dossier(numero="12", intitule="Stocks", activite_id=activite.id)
    session.add(dossier)
    session.commit()
    seance = Seance(dossier_id=dossier.id, activite_id=activite.id, numero=1, titre="Le stock moyen")
    session.add(seance)
    session.commit()
    session.add(Fichier(seance_id=seance.id, nom="cours.docx", chemin="cours/x/cours.docx", type="docx",
                        texte_extrait="Le stock moyen est la moyenne du stock initial et du stock final.", texte_lu=True))  # fmt: skip
    session.commit()
    return SimpleNamespace(activite=activite, dossier=dossier, seance=seance)


def test_generer_avec_une_entreprise_reelle_proposee(app, session, faux_ia, cours):
    faux_ia.reponse = reponse_ia(entreprise={"nom": "Grande Enseigne", "secteur": "Distribution", "activite": "Magasins", "themes": "stocks", "donnees_fictives": "CA 10 M€"})
    demande = gen.Demande(texte="Contrôle sur les stocks", type="controle", source=f"a:{cours.activite.id}", mode_entreprise="reelle")
    document = gen.generer(session, app.state.emplacements, demande)
    message = faux_ia.envois[0]["messages"][0]["content"]
    assert "Contrôle sur les stocks" in message and "Le stock moyen est la moyenne" in message
    assert f"Activité {cours.activite.code}" in message and "Compétence" in message
    assert "choisis une entreprise réelle" in message
    assert document.activite_id == cours.activite.id and document.type == "controle"
    entreprise = session.get(Entreprise, document.entreprise_id)
    assert entreprise.nom == "Grande Enseigne" and entreprise.reelle and entreprise.donnees_fictives == ""
    assert document.contenu.endswith("*Chiffres fictifs à but pédagogique.*")  # mention ajoutée d'office
    assert document.corrige.startswith("## Corrigé")


def test_entreprise_fictive_reutilisee_avec_ses_chiffres(app, session, faux_ia, cours):
    fictive = banque.creer(session, "Atelier Exemple", False, donnees_fictives="12 salariés, CA 1,2 M€")
    demande = gen.Demande(texte="Exercice paie", type="exercice", mode_entreprise="fictive", entreprise_id=fictive.id, corrige=False)
    document = gen.generer(session, app.state.emplacements, demande)
    message = faux_ia.envois[0]["messages"][0]["content"]
    assert "Atelier Exemple" in message and "12 salariés, CA 1,2 M€" in message
    assert document.entreprise_id == fictive.id and document.corrige == ""
    assert "Chiffres fictifs" not in document.contenu  # pas de mention pour une entreprise fictive


def test_entreprise_fictive_inventee_rejoint_la_banque(app, session, faux_ia):
    faux_ia.reponse = reponse_ia(entreprise={"nom": "Papeterie Durand", "secteur": "Commerce", "activite": "Fournitures", "themes": "stocks", "donnees_fictives": "8 salariés"})
    document = gen.generer(session, app.state.emplacements, gen.Demande(texte="Fiche d'activité", type="fiche", mode_entreprise="fictive"))
    entreprise = session.get(Entreprise, document.entreprise_id)
    assert (entreprise.nom, entreprise.reelle, entreprise.donnees_fictives) == ("Papeterie Durand", False, "8 salariés")


def test_sans_entreprise_ni_demande(app, session, faux_ia):
    document = gen.generer(session, app.state.emplacements, gen.Demande(texte="QCM", type="exercice", format="qcm", mode_entreprise="aucune"))
    assert document.entreprise_id is None and "Sans entreprise." in faux_ia.envois[0]["messages"][0]["content"]
    with pytest.raises(ErreurSaisie):
        gen.generer(session, app.state.emplacements, gen.Demande(texte="  ", source=""))


def test_options_deux_sujets_et_version_adaptee(app, session, faux_ia):
    faux_ia.reponse = reponse_ia(sujet_b="# Sujet B", version_adaptee="# Version adaptée")
    demande = gen.Demande(texte="Contrôle", deux_sujets=True, adaptee=True, mode_entreprise="aucune")
    document = gen.generer(session, app.state.emplacements, demande)
    assert (document.contenu_b, document.adapte) == ("# Sujet B", "# Version adaptée")
    assert "deux sujets A et B" in faux_ia.envois[0]["messages"][0]["content"]


def test_exports_word_et_pdf(app, session, faux_ia):
    faux_ia.reponse = reponse_ia(entreprise={"nom": "Grande Enseigne", "secteur": "", "activite": "", "themes": "", "donnees_fictives": ""}, sujet_b="# Sujet B\n\nAutres données.")
    document = gen.generer(session, app.state.emplacements, gen.Demande(texte="Contrôle", deux_sujets=True, mode_entreprise="reelle"))
    emplacements = app.state.emplacements
    word = gen.exporter(session, emplacements, document, "sujet", "docx")
    assert word.parent == emplacements.fichiers / "generes" and word.suffix == ".docx"
    textes = [p.text for p in docx.Document(word).paragraphs]
    assert "Contrôle · Les stocks" in textes and "Sujet B" in textes and any("Chiffres fictifs" in t for t in textes)
    pdf = gen.exporter(session, emplacements, document, "corrige", "pdf")
    texte = "\n".join(p.extract_text() for p in PdfReader(pdf).pages)
    assert "Corrigé" in texte and "Stock moyen = 100." in texte and "Chiffres fictifs à but pédagogique" in texte
    document.corrige = ""
    with pytest.raises(ErreurSaisie):
        gen.exporter(session, emplacements, document, "corrige", "pdf")


def test_compter_les_controles(app, session, faux_ia):
    for type_ in ("controle", "examen", "exercice"):
        gen.generer(session, app.state.emplacements, gen.Demande(texte="x", type=type_, mode_entreprise="aucune"))
    assert gen.compter_controles(session) == 2


def test_sources(session, cours):
    assert gen.lire_source(session, f"d:{cours.dossier.id}").seances[0].id == cours.seance.id
    assert gen.lire_source(session, f"s:{cours.seance.id}").seance.id == cours.seance.id
    bloc = gen.lire_source(session, f"b:{cours.activite.bloc_id}")
    assert len(bloc.activites) == 3 and bloc.libelle.startswith("Bloc BC2")
    assert gen.lire_source(session, "n'importe quoi").libelle == ""
    texte, raccourci = gen.texte_des_cours([cours.seance])
    assert "stock moyen" in texte and not raccourci


# --- Banque d'entreprises -----------------------------------------------------------


def test_banque_d_entreprises(app, session, faux_ia):
    faux_ia.reponse = SimpleNamespace(stop_reason="end_turn", model=ia.MODELE, content=[SimpleNamespace(type="text", text=json.dumps(
        {"secteur": "Transport", "activite": "Colis", "themes": "relation client", "regles_chiffres": "Chiffres fictifs."}))])  # fmt: skip
    reelle = banque.ajouter_reelle(session, app.state.emplacements, "Transports Exemple")
    assert (reelle.reelle, reelle.secteur, reelle.donnees_fictives) == (True, "Transport", "")
    assert faux_ia.envois[-1]["output_config"]["effort"] == "low"
    with pytest.raises(ErreurSaisie):
        banque.creer(session, "transports exemple", True)  # déjà dans la banque (sans tenir compte des majuscules)
    faux_ia.reponse = SimpleNamespace(stop_reason="end_turn", model=ia.MODELE, content=[SimpleNamespace(type="text", text=json.dumps(
        {"nom": "Fleurs Martin", "secteur": "Fleuriste", "activite": "Boutique", "themes": "vente", "donnees_fictives": "3 salariés"}))])  # fmt: skip
    fictive = banque.inventer(session, app.state.emplacements, "commerce de proximité")
    assert (fictive.reelle, fictive.donnees_fictives) == (False, "3 salariés")
    assert [e.nom for e in banque.lister(session, "fictives")] == ["Fleurs Martin"]
    banque.modifier(session, fictive, nom="Fleurs Martin", secteur="Fleuriste", activite="", themes="", regles_chiffres="", donnees_fictives="4 salariés", fil_rouge=True)
    assert banque.lister(session)[0].nom == "Fleurs Martin"  # le fil rouge en premier


# --- Écrans -------------------------------------------------------------------------


def test_sans_cle_le_generateur_est_grise(client):
    page = client.get("/generateur").text
    assert "Clé API nécessaire" in page and re.search(r'bouton--grand"\s+disabled', page)
    assert "Ajouter (infos publiques)</button>" in client.get("/entreprises").text
    assert re.search(r'value="reelle" class="[^"]*"\s+disabled', client.get("/entreprises").text)


def test_generer_depuis_l_ecran(client, app, faux_ia):
    page = client.get("/generateur?demande=Contr%C3%B4le%20type%20BC2").text
    assert "Contrôle type BC2</textarea>" in page and "Clé API nécessaire" not in page
    reponse = client.post("/generateur", data={"texte": "Contrôle type BC2", "type": "controle", "format": "qcm", "duree_min": "60",
                                               "bareme": "20", "mode_entreprise": "aucune", "corrige": "1"}, follow_redirects=False)  # fmt: skip
    assert reponse.status_code == 303
    page = client.get(reponse.headers["location"]).text
    assert "Document généré" in page and "<strong>Mission 1</strong>" in page and "Voir le corrigé" in page
    identifiant = reponse.headers["location"].split("/")[-1].split("?")[0]
    assert "Stock moyen = 100." in client.get(f"/generateur/documents/{identifiant}?vue=corrige").text
    export = client.post(f"/generateur/documents/{identifiant}/export", data={"format": "docx", "partie": "sujet"})
    assert export.status_code == 200 and export.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "Contrôle · Les stocks" in client.get("/bibliotheque/documents").text
    client.post(f"/generateur/documents/{identifiant}/supprimer")
    with Session(app.state.moteur) as session:
        assert session.exec(select(DocumentGenere)).all() == []


def test_erreur_de_l_ia_affichee(client, app, monkeypatch):
    ia.enregistrer_cle(app.state.emplacements, "sk-ant-test-1234567890")

    def echec(cle, parametres):
        raise ia.ErreurIA("Pas de connexion Internet (ou le service est injoignable).")

    monkeypatch.setattr(ia, "_executer", echec)
    reponse = client.post("/generateur", data={"texte": "Contrôle", "mode_entreprise": "aucune"})
    assert reponse.status_code == 400 and "Pas de connexion Internet" in reponse.text and "Contrôle</textarea>" in reponse.text


def test_ecran_entreprises(client, app):
    reponse = client.post("/entreprises", data={"action": "manuelle", "nom": "Atelier Exemple", "reelle": "0"}, follow_redirects=False)
    assert reponse.status_code == 303
    identifiant = re.search(r"id=(\d+)", reponse.headers["location"])[1]
    client.post(f"/entreprises/{identifiant}", data={"nom": "Atelier Exemple", "secteur": "Menuiserie", "fil_rouge": "1", "donnees_fictives": "5 salariés"})
    page = client.get("/entreprises?filtre=fictives").text
    assert "Menuiserie" in page and "fil rouge" in page and "badge--fictive" in page and "5 salariés" in page
    assert f'href="/generateur?entreprise={identifiant}"' in page
    # Le générateur propose l'entreprise fil rouge d'office.
    assert f'<option value="{identifiant}" selected>Atelier Exemple · fil rouge' in client.get("/generateur").text
    assert client.post("/entreprises", data={"action": "manuelle", "nom": "atelier exemple"}).status_code == 400
    client.post(f"/entreprises/{identifiant}/supprimer")
    assert "Atelier Exemple" not in client.get("/entreprises").text


def test_cle_dans_les_parametres(client, app, monkeypatch):
    reponse = client.post("/parametres/cle", data={"cle": "sk-ant-api03-0123456789abcd"}, follow_redirects=False)
    assert reponse.status_code == 303
    page = client.get("/parametres").text
    assert "sk-ant-…abcd" in page and "sk-ant-api03-0123456789abcd" not in page
    monkeypatch.setattr(ia, "_client", lambda cle: SimpleNamespace(models=SimpleNamespace(retrieve=lambda modele: None)))
    assert "La clé fonctionne" in client.post("/parametres/cle/tester").text
    client.post("/parametres/cle/supprimer")
    assert not ia.disponible(app.state.emplacements)
    assert client.post("/parametres/cle", data={"cle": ""}).status_code == 400


def test_variante_depuis_la_bibliotheque(client, app, session, cours):
    page = client.get(f"/bibliotheque/seances/{cours.seance.id}").text
    assert f"/generateur?source=s:{cours.seance.id}&type=exercice&demande=Une%20variante" in page
    page = client.get(f"/generateur?source=s:{cours.seance.id}&type=exercice").text
    assert f'<option value="s:{cours.seance.id}" selected>Séance 1 · Le stock moyen</option>' in page
