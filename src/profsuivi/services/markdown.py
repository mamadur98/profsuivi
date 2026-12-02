"""Markdown simple des documents générés → aperçu HTML, Word (.docx) et PDF.

Ce qui est reconnu : titres (#, ##, ###), paragraphes, listes (« - », « * », « 1. »), tableaux
(| a | b |), citations (« > »), séparateurs (---), gras (**…**) et italique (*…*).
"""

import re
from dataclasses import dataclass, field
from html import escape

from markupsafe import Markup


@dataclass
class Bloc:
    genre: str  # titre | paragraphe | liste | tableau | citation | separateur
    texte: str = ""
    niveau: int = 0  # titres : 1 à 3
    ordonnee: bool = False  # listes numérotées
    elements: list = field(default_factory=list)  # éléments d'une liste, lignes d'un tableau


_TITRE = re.compile(r"^(#{1,6})\s+(.*)$")
_PUCE = re.compile(r"^\s*[-*•]\s+(.*)$")
_NUMERO = re.compile(r"^\s*\d+[.)]\s+(.*)$")
_SEPARATEUR = re.compile(r"^\s*(-{3,}|\*{3,}|_{3,})\s*$")
_LIGNE_ALIGNEMENT = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _cellules(ligne: str) -> list[str]:
    ligne = ligne.strip()
    if ligne.startswith("|"):
        ligne = ligne[1:]
    if ligne.endswith("|"):
        ligne = ligne[:-1]
    return [c.strip() for c in ligne.split("|")]


def analyser(texte: str) -> list[Bloc]:
    blocs: list[Bloc] = []
    paragraphe: list[str] = []

    def fermer_paragraphe():
        if paragraphe:
            blocs.append(Bloc("paragraphe", " ".join(paragraphe)))
            paragraphe.clear()

    lignes = (texte or "").replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lignes):
        ligne = lignes[i]
        brute = ligne.strip()
        if not brute:
            fermer_paragraphe()
        elif _SEPARATEUR.match(brute):
            fermer_paragraphe()
            blocs.append(Bloc("separateur"))
        elif trouve := _TITRE.match(brute):
            fermer_paragraphe()
            blocs.append(Bloc("titre", trouve[2].strip().rstrip("#").strip(), niveau=min(3, len(trouve[1]))))
        elif brute.startswith("|"):
            fermer_paragraphe()
            lignes_tableau = []
            while i < len(lignes) and lignes[i].strip().startswith("|"):
                if not _LIGNE_ALIGNEMENT.match(lignes[i]):
                    lignes_tableau.append(_cellules(lignes[i]))
                i += 1
            largeur = max(len(l) for l in lignes_tableau)
            blocs.append(Bloc("tableau", elements=[l + [""] * (largeur - len(l)) for l in lignes_tableau]))
            continue
        elif _PUCE.match(ligne) or _NUMERO.match(ligne):
            fermer_paragraphe()
            ordonnee = bool(_NUMERO.match(ligne))
            elements = []
            while i < len(lignes) and (trouve := (_NUMERO if ordonnee else _PUCE).match(lignes[i])):
                elements.append(trouve[1].strip())
                i += 1
                # Une ligne indentée qui suit prolonge l'élément.
                while i < len(lignes) and lignes[i].startswith(("  ", "\t")) and lignes[i].strip() and not (_PUCE.match(lignes[i]) or _NUMERO.match(lignes[i])):
                    elements[-1] += " " + lignes[i].strip()
                    i += 1
            blocs.append(Bloc("liste", ordonnee=ordonnee, elements=elements))
            continue
        elif brute.startswith(">"):
            fermer_paragraphe()
            citation = []
            while i < len(lignes) and lignes[i].strip().startswith(">"):
                citation.append(lignes[i].strip()[1:].strip())
                i += 1
            blocs.append(Bloc("citation", " ".join(citation)))
            continue
        else:
            paragraphe.append(brute)
        i += 1
    fermer_paragraphe()
    return blocs


# --- Mise en forme dans une ligne ---------------------------------------------------

_GRAS = re.compile(r"\*\*(.+?)\*\*")
_ITALIQUE = re.compile(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])")


def morceaux(texte: str) -> list[tuple[str, bool, bool]]:
    """Découpe une ligne en (texte, gras, italique)."""
    resultat = []
    for i, partie in enumerate(_GRAS.split(texte)):
        gras = i % 2 == 1
        for j, sous_partie in enumerate(_ITALIQUE.split(partie)):
            if sous_partie:
                resultat.append((sous_partie, gras, j % 2 == 1))
    return resultat


def texte_brut(texte: str) -> str:
    return "".join(m for m, _, _ in morceaux(texte))


def _html_ligne(texte: str) -> str:
    sortie = []
    for morceau, gras, italique in morceaux(texte):
        fragment = escape(morceau)
        if italique:
            fragment = f"<em>{fragment}</em>"
        if gras:
            fragment = f"<strong>{fragment}</strong>"
        sortie.append(fragment)
    return "".join(sortie)


def en_html(texte: str) -> Markup:
    """Aperçu à l'écran (tout le texte est échappé : rien n'est interprété comme du HTML)."""
    sortie = []
    for bloc in analyser(texte):
        if bloc.genre == "titre":
            niveau = bloc.niveau + 1  # h2 à h4 : le h1 est celui de la page
            sortie.append(f"<h{niveau}>{_html_ligne(bloc.texte)}</h{niveau}>")
        elif bloc.genre == "paragraphe":
            sortie.append(f"<p>{_html_ligne(bloc.texte)}</p>")
        elif bloc.genre == "citation":
            sortie.append(f"<blockquote>{_html_ligne(bloc.texte)}</blockquote>")
        elif bloc.genre == "separateur":
            sortie.append("<hr>")
        elif bloc.genre == "liste":
            balise = "ol" if bloc.ordonnee else "ul"
            elements = "".join(f"<li>{_html_ligne(e)}</li>" for e in bloc.elements)
            sortie.append(f"<{balise}>{elements}</{balise}>")
        elif bloc.genre == "tableau":
            entete, *corps = bloc.elements
            tete = "".join(f"<th>{_html_ligne(c)}</th>" for c in entete)
            lignes = "".join("<tr>" + "".join(f"<td>{_html_ligne(c)}</td>" for c in ligne) + "</tr>" for ligne in corps)
            sortie.append(f'<div class="tableau-defilant"><table><thead><tr>{tete}</tr></thead><tbody>{lignes}</tbody></table></div>')
    return Markup("\n".join(sortie))


# --- Word ---------------------------------------------------------------------------


def _runs_docx(paragraphe, texte: str) -> None:
    for morceau, gras, italique in morceaux(texte):
        run = paragraphe.add_run(morceau)
        run.bold = gras or None
        run.italic = italique or None


def vers_docx(document, texte: str) -> None:
    """Ajoute le Markdown à un document python-docx."""
    for bloc in analyser(texte):
        if bloc.genre == "titre":
            titre = document.add_heading(level=bloc.niveau)
            _runs_docx(titre, bloc.texte)
        elif bloc.genre == "paragraphe":
            _runs_docx(document.add_paragraph(), bloc.texte)
        elif bloc.genre == "citation":
            _runs_docx(document.add_paragraph(style="Quote"), bloc.texte)
        elif bloc.genre == "separateur":
            document.add_paragraph("")
        elif bloc.genre == "liste":
            style = "List Number" if bloc.ordonnee else "List Bullet"
            for element in bloc.elements:
                _runs_docx(document.add_paragraph(style=style), element)
        elif bloc.genre == "tableau":
            tableau = document.add_table(rows=len(bloc.elements), cols=len(bloc.elements[0]))
            tableau.style = "Table Grid"
            for r, ligne in enumerate(bloc.elements):
                for c, cellule in enumerate(ligne):
                    paragraphe = tableau.cell(r, c).paragraphs[0]
                    _runs_docx(paragraphe, f"**{cellule}**" if r == 0 and cellule else cellule)
            document.add_paragraph("")


# --- PDF ----------------------------------------------------------------------------


def _pdf_ligne(texte: str) -> str:
    """Le gras au format de fpdf2 (**…**) ; l'italique est rendu en texte normal."""
    return "".join(f"**{m}**" if gras else m for m, gras, _ in morceaux(texte)).replace("****", "")


def vers_pdf(document, texte: str) -> None:
    """Ajoute le Markdown à un DocumentPDF (services/pdf.py)."""
    from .pdf import propre

    for bloc in analyser(texte):
        if bloc.genre == "titre":
            if bloc.niveau == 1:
                document.section(texte_brut(bloc.texte))
            else:
                document.ln(2)
                document.set_font("InterSemi", "", 12 if bloc.niveau == 2 else 11)
                document.multi_cell(0, 6, propre(texte_brut(bloc.texte)), new_x="LMARGIN", new_y="NEXT", align="L")
                document.ln(1)
        elif bloc.genre in ("paragraphe", "citation"):
            document.set_font("Inter", "", 10)
            if bloc.genre == "citation":
                document.set_x(document.l_margin + 6)
            document.multi_cell(0, 5.2, propre(_pdf_ligne(bloc.texte)), markdown=True, new_x="LMARGIN", new_y="NEXT", align="L")
            document.ln(2)
        elif bloc.genre == "separateur":
            document.ln(3)
        elif bloc.genre == "liste":
            document.set_font("Inter", "", 10)
            for numero, element in enumerate(bloc.elements, start=1):
                marque = f"{numero}." if bloc.ordonnee else "•"
                document.set_x(document.l_margin + 2)
                document.cell(6, 5.2, marque)
                document.multi_cell(0, 5.2, propre(_pdf_ligne(element)), markdown=True, new_x="LMARGIN", new_y="NEXT", align="L")
            document.ln(2)
        elif bloc.genre == "tableau":
            entete, *corps = bloc.elements
            document.tableau([texte_brut(c) for c in entete], [[texte_brut(c) for c in ligne] for ligne in corps], vide="")
