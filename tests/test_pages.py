import html
import re

import pytest

from profsuivi.navigation import ECRANS, PARAMETRES

TOUS_LES_ECRANS = [*ECRANS, PARAMETRES]


@pytest.mark.parametrize("ecran", TOUS_LES_ECRANS, ids=lambda e: e.chemin)
def test_chaque_ecran_s_affiche_avec_son_lien_actif(client, ecran):
    reponse = client.get(ecran.chemin)
    assert reponse.status_code == 200
    assert f"<title>{html.escape(ecran.titre)} · ProfSuivi</title>" in reponse.text
    assert f'href="{ecran.chemin}" class="menu-lien actif" aria-current="page"' in reponse.text
    assert reponse.text.count('aria-current="page"') == 1


def test_menu_dans_l_ordre_du_cahier_des_charges(client):
    texte = client.get("/").text
    titres = [
        "Tableau de bord", "Emploi du temps", "Suivi du référentiel", "Générateur",
        "Cahier de textes", "Bibliothèque de cours", "Calendrier &amp; stages",
        "Entreprises", "Établissements", "Paramètres", "Démarrer une nouvelle année",
    ]  # fmt: skip
    positions = [texte.index(f">{titre}<") for titre in titres]
    assert positions == sorted(positions)


def test_tous_les_ecrans_du_menu_sont_construits(client):
    from profsuivi.navigation import ECRANS

    for ecran in ECRANS:
        reponse = client.get(ecran.chemin)
        assert reponse.status_code == 200 and "Cet écran sera construit" not in reponse.text, ecran.chemin


def test_tableau_de_bord_salue_et_liste_les_etablissements(client):
    texte = client.get("/").text
    assert "<h1>Bonjour Camille Exemple</h1>" in texte
    assert "Année 2026-2027" in texte
    assert "Lycée Exemple" in texte


def test_parametres_montre_le_dossier_de_donnees(client, dossier_donnees):
    assert str(dossier_donnees.resolve()) in client.get("/parametres").text


def test_charte(client):
    texte = client.get("/charte").text
    assert "Charte visuelle" in texte
    assert "conic-gradient(var(--fait-moi) 0% 34%, var(--fait-titulaire) 34% 58%" in texte


def test_sante(client):
    assert client.get("/sante").json()["application"] == "ProfSuivi"


def test_page_introuvable_en_francais(client):
    reponse = client.get("/nexiste-pas")
    assert reponse.status_code == 404
    assert "Page introuvable" in reponse.text


@pytest.mark.parametrize(
    "chemin",
    [
        "/static/css/profsuivi.css",
        "/static/js/htmx.min.js",
        "/static/js/app.js",
        "/static/fonts/inter-latin-wght-normal.woff2",
        "/static/fonts/space-grotesk-latin-wght-normal.woff2",
        "/static/img/favicon.svg",
    ],
)
def test_ressources_servies_localement(client, chemin):
    assert client.get(chemin).status_code == 200


@pytest.mark.parametrize("chemin", [e.chemin for e in TOUS_LES_ECRANS] + ["/charte"])
def test_aucune_ressource_externe(client, chemin):
    """L'appli doit fonctionner sans Internet : pas de police ni de script venant d'un CDN."""
    texte = client.get(chemin).text
    assert not re.search(r'(?:src|href)="(?:https?:)?//', texte)


def test_css_sans_ressource_externe(client):
    assert "http" not in client.get("/static/css/profsuivi.css").text
