"""Fiche PDF « ProfSuivi · Mode d'emploi », produite avec le moteur PDF de l'application.

Pour la refaire après un changement :  uv run python docs/mode_emploi.py docs/ProfSuivi_mode_emploi.pdf
"""

import sys
from datetime import date
from pathlib import Path

from profsuivi.services import markdown
from profsuivi.services.pdf import BLEU, BLEU_PALE, FOND, GRIS_PISTE, TEXTE, TEXTE_2, DocumentPDF, propre

SORTIE = Path(sys.argv[1])
MAC = "curl -fsSL https://raw.githubusercontent.com/mamadur98/profsuivi/main/install.sh | bash"
WINDOWS = "irm https://raw.githubusercontent.com/mamadur98/profsuivi/main/install.ps1 | iex"


class Fiche(DocumentPDF):
    def commande(self, texte: str) -> None:
        """La ligne à copier, dans un encadré, en police à chasse fixe."""
        if self.get_y() > self.h - 40:
            self.add_page()
        taille = 9.5  # une seule ligne : une commande coupée en deux ne marcherait plus une fois collée
        self.set_font("Courier", "B", taille)
        while self.get_string_width(texte) > self.epw - 10 and taille > 6.5:
            taille -= 0.25
            self.set_font("Courier", "B", taille)
        hauteur = 6 * len(self.multi_cell(self.epw - 10, 6, texte, dry_run=True, output="LINES")) + 6
        y = self.get_y()
        self.set_fill_color(*FOND)
        self.set_draw_color(*GRIS_PISTE)
        self.rect(self.l_margin, y, self.epw, hauteur, style="DF", round_corners=True, corner_radius=2)
        self.set_xy(self.l_margin + 5, y + 3)
        self.set_text_color(*TEXTE)
        self.multi_cell(self.epw - 10, 6, texte, new_x="LMARGIN", new_y="NEXT", align="L")
        self.set_y(y + hauteur + 3)

    def encadre(self, titre: str, texte: str) -> None:
        if self.get_y() > self.h - 45:
            self.add_page()
        y = self.get_y()
        self.set_font("Inter", "", 9.5)
        lignes = len(self.multi_cell(self.epw - 12, 5, propre(texte), dry_run=True, output="LINES"))
        hauteur = 5 * lignes + 14
        self.set_fill_color(*BLEU_PALE)
        self.rect(self.l_margin, y, self.epw, hauteur, style="F", round_corners=True, corner_radius=2)
        self.set_fill_color(*BLEU)
        self.rect(self.l_margin, y, 1.6, hauteur, style="F")
        self.set_xy(self.l_margin + 6, y + 4)
        self.set_font("InterSemi", "", 10)
        self.cell(0, 5, propre(titre), new_x="LMARGIN", new_y="NEXT")
        self.set_x(self.l_margin + 6)
        self.set_font("Inter", "", 9.5)
        self.multi_cell(self.epw - 12, 5, propre(texte), new_x="LMARGIN", new_y="NEXT", align="L")
        self.set_y(y + hauteur + 4)

    def texte(self, contenu: str) -> None:
        markdown.vers_pdf(self, contenu)


pdf = Fiche("ProfSuivi · Mode d'emploi", entete="ProfSuivi · Mode d'emploi", edite_le=date.today())
pdf.add_page()
pdf.titre("ProfSuivi · Mode d'emploi", surtitre="Le suivi de tes classes, sur ton ordinateur")
pdf.texte("""ProfSuivi est une application **gratuite** qui tourne **sur ton ordinateur** et s'ouvre dans ton navigateur. Pas de compte à créer, pas d'abonnement : **tes données restent chez toi**, et l'application marche même sans Internet.

Elle t'aide à :

- suivre ta progression dans le référentiel (fait par le titulaire, fait par toi), groupe par groupe ;
- compter tes heures de cours faites et prévues, vacances, jours fériés et PFMP déduits ;
- tenir ton cahier de textes en pointant chaque séance « faite » ou « annulée » ;
- ranger tes cours (Word, PDF, PowerPoint) par activité et par dossier ;
- générer avec l'IA des exercices, fiches, contrôles et sujets type examen (facultatif) ;
- exporter en PDF un récapitulatif de tes heures ou un bilan complet.

Aucune donnée d'élève n'est enregistrée : ni nom, ni note, ni absence.""")

pdf.section("1. Installer ProfSuivi (une seule fois)")
pdf.texte("Il suffit de **copier une ligne**, de la coller dans une fenêtre de commande, puis d'appuyer sur **Entrée**. Aucun droit d'administrateur n'est nécessaire.")
pdf.texte("### Sur Mac\n\n1. Ouvre l'application **Terminal** : appuie sur Cmd + Espace, tape « Terminal », puis Entrée.\n2. Copie la ligne ci-dessous, colle-la dans le Terminal (Cmd + V), puis appuie sur Entrée :")
pdf.commande(MAC)
pdf.texte("### Sur Windows\n\n1. Ouvre **PowerShell** : clique sur le menu Démarrer, tape « PowerShell », puis Entrée.\n2. Copie la ligne ci-dessous, colle-la dans PowerShell (clic droit ou Ctrl + V), puis appuie sur Entrée :")
pdf.commande(WINDOWS)
pdf.texte("""L'installation prend une à trois minutes. La fenêtre affiche chaque étape en français, puis :

- un raccourci **ProfSuivi** apparaît sur ton bureau (et dans le menu Démarrer sous Windows) ;
- ProfSuivi s'ouvre tout seul dans ton navigateur, sur l'assistant de démarrage.""")
pdf.encadre("Sécurité", "Ces lignes téléchargent ProfSuivi depuis son dépôt officiel : github.com/mamadur98/profsuivi. N'utilise que ces lignes-là, recopiées depuis cette fiche ou depuis le dépôt.")

pdf.section("2. Ouvrir ProfSuivi au quotidien")
pdf.texte("""1. Double-clique sur le raccourci **ProfSuivi** de ton bureau.
2. Une fenêtre noire (le terminal) s'ouvre, puis ton navigateur affiche ProfSuivi à l'adresse **http://localhost:8000**.
3. **Laisse la fenêtre noire ouverte** pendant que tu travailles. Pour arrêter ProfSuivi, ferme-la.

L'adresse localhost veut dire « cet ordinateur » : personne d'autre ne peut voir ton ProfSuivi.""")

pdf.section("3. Premiers pas")
pdf.texte("""Au premier lancement, un **assistant** te guide en quatre étapes :

1. **Profil** : ton nom, ta matière, l'année scolaire ;
2. **Établissements** : où tu enseignes cette année ;
3. **Classes** : chaque classe, avec ses groupes s'il y en a (par exemple G1, G2) ;
4. **Référentiel** : le Bac Pro AGOrA est fourni ; un autre diplôme peut s'importer.

Ensuite, deux réglages rendent tout le reste automatique :

- **Emploi du temps** : ajoute tes créneaux de la semaine (et l'alternance semaine A / semaine B si ton établissement l'utilise) ;
- **Calendrier & stages** : les dates de ton remplacement, tes vacances (import du calendrier officiel selon ta zone) et les PFMP.""")

pdf.section("4. Les écrans, au fil des semaines")
pdf.tableau(
    ["Écran", "À quoi il sert"],
    [
        ["Tableau de bord", "Vue d'ensemble : progression, heures faites et prévues, alertes (retard, écart entre groupes), bilan PDF."],
        ["Emploi du temps", "Tes créneaux de la semaine. Import possible depuis une photo (avec l'IA)."],
        ["Suivi du référentiel", "Où en est chaque groupe : un clic sur un statut le fait avancer. Export PDF."],
        ["Cahier de textes", "Chaque séance passée est à pointer : « Faite » (avec la séance de ta bibliothèque) ou « Annulée » (avec le motif). Récapitulatif mensuel PDF."],
        ["Bibliothèque de cours", "Tes cours rangés par activité et par dossier, recherche dans le texte, ta méthodologie."],
        ["Calendrier & stages", "Remplacement, vacances, jours fériés, PFMP : le calcul de tes heures prévues."],
        ["Générateur", "Exercices, fiches, contrôles, sujets type examen à partir de tes cours (avec l'IA). Export Word et PDF."],
        ["Entreprises", "Les entreprises réelles ou fictives qui servent de contexte aux documents."],
        ["Établissements", "Classes, groupes, salles, contacts utiles et infos pratiques."],
        ["Paramètres", "Profil, IA, zone de vacances, sauvegardes, mises à jour."],
    ],
    largeurs=(1.2, 3.8),
)
pdf.encadre("Le bon réflexe", "Une pastille orange à côté de « Cahier de textes » indique les séances passées à pointer. Pointe-les au fil de l'eau : tes heures et ta progression se mettent à jour toutes seules.")

pdf.section("5. L'IA (facultatif)")
pdf.texte("""Les fonctions IA (générateur, analyse du texte du titulaire, lecture d'une photo d'emploi du temps, séance « dans ton style ») demandent un compte chez un service d'IA. **Sans IA, tout le reste marche** : ces boutons sont simplement grisés.

Tout se règle dans **Paramètres › Intelligence artificielle** :

- **Claude (recommandé)** : crée un compte sur console.anthropic.com, ajoute un peu de crédit, crée une « API Key », colle-la dans ProfSuivi, puis clique sur « Tester ».
- **Autre service** : Mistral, OpenAI (ChatGPT), Google Gemini, OpenRouter ou Ollama (une IA installée sur ton ordinateur, gratuite). Choisis le service, écris le nom du modèle, colle ta clé, puis « Tester ».

**Coût** : tu paies le service d'IA à l'usage. Avec Claude, un document coûte en général de quelques centimes à quelques dizaines de centimes ; un usage régulier revient à quelques euros par mois. Ta clé reste sur ton ordinateur.""")

pdf.section("6. Tes données et tes sauvegardes")
pdf.texte("""Tout ce que tu saisis est rangé dans le dossier **ProfSuivi-donnees** de ton dossier personnel. Il est séparé de l'application : une mise à jour n'y touche jamais.

- **Sauvegarder** : Paramètres › « Exporter une sauvegarde » télécharge un fichier .zip. Range-le sur une clé USB ou dans ton espace en ligne, par exemple chaque mois.
- **Restaurer** : Paramètres › « Restaurer », puis choisis ton fichier .zip. Pratique aussi pour passer à un autre ordinateur.
- **Nouvelle année** : le bouton « Démarrer une nouvelle année », en bas du menu, archive l'année en cours (toujours consultable) et repart de zéro, en gardant tes cours.""")

pdf.section("7. Mettre à jour")
pdf.texte("""Quand une nouvelle version est publiée : **Paramètres › Version et mises à jour › « Vérifier les mises à jour »**, puis « Installer ». Ferme ensuite ProfSuivi (la fenêtre noire) et relance-le.

Autre solution, toujours possible : relance la ligne d'installation de la partie 1. Elle met ProfSuivi à jour **sans toucher à tes données**. Dans les deux cas, une sauvegarde est faite avant.""")

pdf.section("8. En cas de souci")
pdf.tableau(
    ["Ce qui se passe", "Que faire"],
    [
        ["Le navigateur ne s'ouvre pas", "Ouvre-le toi-même à l'adresse http://localhost:8000."],
        ["« ProfSuivi est déjà ouvert »", "Il tourne déjà : va sur http://localhost:8000."],
        ["« Le port 8000 est déjà utilisé »", "Un autre programme utilise cette adresse : ferme-le, ou redémarre l'ordinateur."],
        ["Les boutons IA sont grisés", "L'IA n'est pas réglée : Paramètres › Intelligence artificielle."],
        ["« Vérifier les mises à jour » échoue", "Relance la ligne d'installation de la partie 1."],
        ["J'ai fait une fausse manœuvre", "Paramètres › Sauvegardes automatiques : ProfSuivi en garde plusieurs."],
    ],
    largeurs=(2, 3),
)
pdf.texte("### Désinstaller\n\nSur Mac, dans le Terminal :")
pdf.commande("bash ~/ProfSuivi/uninstall.sh")
pdf.texte("Sur Windows, dans PowerShell :")
pdf.commande('powershell -ExecutionPolicy ByPass -File "$HOME\\ProfSuivi\\uninstall.ps1"')
pdf.texte("Le script supprime l'application et ses raccourcis. Il **demande avant de supprimer tes données** et propose d'en faire une copie sur ton bureau.")
pdf.mention("Plus d'informations : github.com/mamadur98/profsuivi")

pdf.output(str(SORTIE))
print(SORTIE, pdf.page_no(), "pages")
