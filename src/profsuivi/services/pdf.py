"""Moteur d'export PDF (fpdf2).

Les polices de l'interface (Inter, Space Grotesk, licence OFL) sont embarquées dans le PDF :
il s'affiche à l'identique partout, accents compris. Elles sont dans `polices/`, converties en
TTF depuis les polices web de `static/fonts/` (fpdf2 ne lit pas le format woff2).

Utilisé par le récapitulatif mensuel (lot 5) et par les exports d'écran et le bilan (lot 11).
"""

import math
import re
import unicodedata
from collections.abc import Sequence
from datetime import date
from functools import cache
from pathlib import Path

from fpdf import FPDF
from fpdf.fonts import FontFace

from .. import format_fr
from ..config import Emplacements

DOSSIER_POLICES = Path(__file__).resolve().parent.parent / "polices"
SOUS_DOSSIER = "exports"

# Couleurs de la charte (static/css/profsuivi.css), en RVB.
TEXTE = (22, 24, 29)
TEXTE_2 = (91, 97, 110)
BLEU = (47, 75, 216)
BLEU_CLAIR = (157, 176, 242)
BLEU_PALE = (227, 233, 252)
VERT = (15, 138, 126)
ORANGE = (217, 102, 31)
ORANGE_PALE = (253, 240, 227)
VIOLET = (122, 76, 194)
ROUGE = (179, 38, 30)
GRIS_PISTE = (230, 232, 238)
GRIS_LIGNE = (238, 240, 243)
FOND = (245, 246, 248)

# Caractères absents des polices embarquées (jeu latin), remplacés par un équivalent.
_EQUIVALENTS = {
    "\u202f": "\u00a0", "\u2009": " ", "\u200b": "", "\u2192": "->", "\u2190": "<-", "\u21d2": "=>",
    "\u2610": "[ ]", "\u2611": "[x]", "\u2612": "[x]", "\u25a1": "[ ]", "\u2713": "v", "\u2714": "v", "\u2717": "x",
    "\u2264": "<=", "\u2265": ">=", "\u2260": "!=", "\u00d7": "x", "\u2248": "~", "\u25cf": "\u2022", "\u25aa": "\u2022",
}


@cache
def _caracteres_disponibles() -> frozenset[int]:
    from fontTools.ttLib import TTFont

    return frozenset(TTFont(DOSSIER_POLICES / "Inter-Regular.ttf").getBestCmap())


def _caractere(c: str) -> str:
    if c in "\n\t" or ord(c) in _caracteres_disponibles():
        return c
    if c in _EQUIVALENTS:
        return _EQUIVALENTS[c]
    base = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
    return base if base and all(ord(x) in _caracteres_disponibles() for x in base) else "?"


def propre(texte: object) -> str:
    """Le texte, avec un équivalent pour chaque caractère que les polices du PDF n'ont pas."""
    texte = str(texte if texte is not None else "")
    disponibles = _caracteres_disponibles()
    if all(ord(c) in disponibles or c in "\n\t" for c in texte):
        return texte
    return "".join(_caractere(c) for c in texte)


def nom_de_fichier(*morceaux: str, extension: str = "pdf") -> str:
    """« Récap », « Lycée Exemple », « 2027-01 » → « Recap_Lycee_Exemple_2027-01.pdf »."""
    parties = []
    for morceau in morceaux:
        ascii_ = unicodedata.normalize("NFKD", morceau or "").encode("ascii", "ignore").decode()
        ascii_ = re.sub(r"[^A-Za-z0-9-]+", "_", ascii_).strip("_")
        if ascii_:
            parties.append(ascii_[:60])
    return "_".join(parties or ["export"]) + f".{extension}"


def dossier_exports(emplacements: Emplacements) -> Path:
    dossier = emplacements.fichiers / SOUS_DOSSIER
    dossier.mkdir(parents=True, exist_ok=True)
    return dossier


def lister_exports(emplacements: Emplacements, nombre: int = 10) -> list[Path]:
    """Les derniers fichiers exportés, du plus récent au plus ancien."""
    dossier = dossier_exports(emplacements)
    fichiers = [f for f in dossier.iterdir() if f.is_file() and f.suffix.lower() == ".pdf"]
    return sorted(fichiers, key=lambda f: f.stat().st_mtime, reverse=True)[:nombre]


class DocumentPDF(FPDF):
    """Un document A4 aux couleurs de ProfSuivi : en-tête, pied de page numéroté, titres, tableaux."""

    def __init__(self, titre: str, entete: str = "", edite_le: date | None = None) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.titre_document = propre(titre)
        self.texte_entete = propre(entete)
        self.partie = ""  # nom de la partie en cours, rappelé en haut de page
        self.edite_le = edite_le or date.today()
        self.add_font("Inter", "", DOSSIER_POLICES / "Inter-Regular.ttf")
        self.add_font("Inter", "B", DOSSIER_POLICES / "Inter-Bold.ttf")
        self.add_font("Inter", "I", DOSSIER_POLICES / "Inter-Regular.ttf")
        self.add_font("InterSemi", "", DOSSIER_POLICES / "Inter-SemiBold.ttf")
        self.add_font("Grotesk", "", DOSSIER_POLICES / "SpaceGrotesk-Bold.ttf")
        self.set_margins(18, 20, 18)
        self.set_auto_page_break(True, margin=20)
        self.set_title(self.titre_document)
        self.set_creator("ProfSuivi")
        self.set_lang("fr-FR")
        self.alias_nb_pages("{nb}")
        self.set_text_color(*TEXTE)
        self.set_font("Inter", "", 10)

    # --- En-tête et pied de page ---------------------------------------------------

    def header(self) -> None:
        if self.page_no() == 1:
            return
        self.set_font("Inter", "", 8)
        self.set_text_color(*TEXTE_2)
        self.set_y(10)
        self.cell(0, 5, self.texte_entete or self.titre_document, align="L")
        if self.partie:
            self.set_x(self.l_margin)
            self.cell(0, 5, self.partie, align="R")
        self.set_draw_color(*GRIS_PISTE)
        self.line(self.l_margin, 16, self.w - self.r_margin, 16)
        self.set_y(20)
        self.set_text_color(*TEXTE)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Inter", "", 8)
        self.set_text_color(*TEXTE_2)
        self.cell(0, 5, f"Édité avec ProfSuivi le {format_fr.jour(self.edite_le)}", align="L")
        self.set_x(self.l_margin)
        self.cell(0, 5, f"Page {self.page_no()} / {{nb}}", align="R")

    # --- Textes --------------------------------------------------------------------

    def titre(self, texte: str, surtitre: str = "") -> None:
        if surtitre:
            self.set_font("Inter", "", 10)
            self.set_text_color(*TEXTE_2)
            self.multi_cell(0, 5, propre(surtitre), new_x="LMARGIN", new_y="NEXT", align="L")
            self.ln(1)
        self.set_font("Grotesk", "", 22)
        self.set_text_color(*TEXTE)
        self.multi_cell(0, 10, propre(texte), new_x="LMARGIN", new_y="NEXT", align="L")
        self.ln(2)

    def section(self, texte: str, partie: bool = False) -> None:
        """Un titre de section. partie=True : il est aussi rappelé en haut des pages suivantes."""
        if partie:
            self.partie = propre(texte)
        if self.get_y() > self.h - 50:
            self.add_page()
        self.ln(4)
        self.set_font("Grotesk", "", 14)
        self.set_text_color(*TEXTE)
        self.multi_cell(0, 7, propre(texte), new_x="LMARGIN", new_y="NEXT", align="L")
        self.ln(1.5)

    def paragraphe(self, texte: str, taille: float = 10, couleur: tuple[int, int, int] = TEXTE, gras: bool = False) -> None:
        self.set_font("Inter", "B" if gras else "", taille)
        self.set_text_color(*couleur)
        self.multi_cell(0, taille * 0.5, propre(texte), new_x="LMARGIN", new_y="NEXT", align="L")
        self.set_text_color(*TEXTE)
        self.ln(1)

    def mention(self, texte: str) -> None:
        self.paragraphe(texte, taille=9, couleur=TEXTE_2)

    # --- Chiffres clés et tableaux -------------------------------------------------

    def chiffres(self, valeurs: Sequence[tuple[str, str]]) -> None:
        """Une rangée de tuiles « libellé / grande valeur »."""
        if not valeurs:
            return
        if self.get_y() > self.h - 45:
            self.add_page()
        ecart = 4
        largeur = (self.epw - ecart * (len(valeurs) - 1)) / len(valeurs)
        haut = self.get_y()
        for rang, (libelle, valeur) in enumerate(valeurs):
            x = self.l_margin + rang * (largeur + ecart)
            self.set_fill_color(*FOND)
            self.rect(x, haut, largeur, 22, style="F", round_corners=True, corner_radius=2)
            self.set_xy(x + 3.5, haut + 2.5)
            self.set_font("Inter", "", 7.5)
            self.set_text_color(*TEXTE_2)
            self.multi_cell(largeur - 7, 3.4, propre(libelle), align="L", max_line_height=3.4)
            self.set_xy(x + 3.5, haut + 12)
            self.set_font("Grotesk", "", 15)
            self.set_text_color(*TEXTE)
            self.cell(largeur - 7, 8, propre(valeur))
        self.set_fill_color(255, 255, 255)
        self.set_xy(self.l_margin, haut + 26)

    def tableau(
        self,
        entetes: Sequence[str],
        lignes: Sequence[Sequence[object]],
        largeurs: Sequence[float] | None = None,
        alignements: Sequence[str] | None = None,
        vide: str = "Rien à signaler.",
    ) -> None:
        """Un tableau qui se poursuit sur les pages suivantes (en-têtes répétés)."""
        if not lignes:
            self.mention(vide)
            return
        self.set_font("Inter", "", 9)
        self.set_draw_color(*GRIS_LIGNE)
        style_entete = FontFace(family="InterSemi", emphasis="", size_pt=8, color=TEXTE_2, fill_color=FOND)
        self.set_fill_color(255, 255, 255)
        with self.table(
            cell_fill_mode="NONE",
            col_widths=tuple(largeurs) if largeurs else None,
            text_align=tuple(alignements) if alignements else "LEFT",
            headings_style=style_entete,
            line_height=5,
            padding=(1.6, 2),
            borders_layout="HORIZONTAL_LINES",
            first_row_as_headings=True,
            repeat_headings=1,
        ) as table:
            table.row([propre(e) for e in entetes])
            for ligne in lignes:
                table.row([propre(cellule) for cellule in ligne])
        self.ln(3)

    # --- Jauges --------------------------------------------------------------------

    def anneau(self, x: float, y: float, diametre: float, segments: Sequence[tuple[float, tuple[int, int, int]]], valeur: str, legende: str = "") -> None:
        """Une jauge en anneau (comme à l'écran) : segments en pourcentages, le reste en gris."""
        rayon = diametre / 2
        cx, cy = x + rayon, y + rayon
        epaisseur = diametre * 0.12
        self._arc(cx, cy, rayon, 0, 100, GRIS_PISTE, epaisseur)
        debut = 0.0
        for pourcentage, couleur in segments:
            if pourcentage > 0:
                self._arc(cx, cy, rayon, debut, min(100.0, debut + pourcentage), couleur, epaisseur)
            debut += pourcentage
        self.set_font("Grotesk", "", diametre * 0.42)
        self.set_text_color(*TEXTE)
        self.set_xy(x, cy - diametre * 0.13)
        self.cell(diametre, diametre * 0.16, propre(valeur), align="C")
        if legende:
            self.set_font("Inter", "", max(6.5, diametre * 0.14))
            self.set_text_color(*TEXTE_2)
            self.set_xy(x, cy + diametre * 0.05)
            self.cell(diametre, diametre * 0.1, propre(legende), align="C")
        self.set_text_color(*TEXTE)

    def _arc(self, cx: float, cy: float, rayon: float, debut: float, fin: float, couleur: tuple[int, int, int], epaisseur: float) -> None:
        """Arc de cercle épais, de debut % à fin %, dans le sens des aiguilles d'une montre depuis midi."""
        r = rayon - epaisseur / 2
        pas = max(2, int((fin - debut) * 1.2))
        points = []
        for i in range(pas + 1):
            angle = math.radians((debut + (fin - debut) * i / pas) * 3.6 - 90)
            points.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
        self.set_draw_color(*couleur)
        self.set_line_width(epaisseur)
        self.polyline(points)
        self.set_line_width(0.2)

    def barre(self, largeur: float, segments: Sequence[tuple[float, tuple[int, int, int]]], hauteur: float = 3.5) -> None:
        """Barre horizontale en plusieurs parts (pourcentages)."""
        x, y = self.get_x(), self.get_y()
        self.set_fill_color(*GRIS_PISTE)
        self.rect(x, y, largeur, hauteur, style="F", round_corners=True, corner_radius=hauteur / 2)
        debut = x
        for pourcentage, couleur in segments:
            if pourcentage <= 0:
                continue
            l_part = largeur * min(100, pourcentage) / 100
            self.set_fill_color(*couleur)
            self.rect(debut, y, l_part, hauteur, style="F")
            debut += l_part
        self.set_xy(x, y + hauteur + 2)

    # --- Fichier -------------------------------------------------------------------

    def enregistrer(self, emplacements: Emplacements, nom: str) -> Path:
        """Écrit le PDF dans fichiers/exports/ (remplace un fichier du même nom)."""
        chemin = dossier_exports(emplacements) / nom
        self.output(str(chemin))
        return chemin
