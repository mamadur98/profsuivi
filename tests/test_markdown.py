"""Lot 8 : conversion du Markdown des documents générés (aperçu, Word, PDF)."""

import docx
from pypdf import PdfReader

from profsuivi.services import markdown
from profsuivi.services.pdf import DocumentPDF

EXEMPLE = """# Contrôle · Les stocks

**Contexte.** Vous êtes assistant(e) chez *Exemple SA*.

## Mission 1 (6 pts)
1. Calculez le stock moyen.
2. Calculez le taux de rotation.

| Produit | Stock initial | Stock final |
|---|:---:|---|
| A | 120 | 80 |
| B | 40 | 60 |

- [ ] Réponse 1
- [ ] Réponse 2

> Annexe 1 : fiche de stock

---
Fin <script>alert(1)</script>
"""


def test_analyse():
    blocs = markdown.analyser(EXEMPLE)
    genres = [b.genre for b in blocs]
    assert genres == ["titre", "paragraphe", "titre", "liste", "tableau", "liste", "citation", "separateur", "paragraphe"]
    assert blocs[3].ordonnee and blocs[3].elements == ["Calculez le stock moyen.", "Calculez le taux de rotation."]
    assert blocs[4].elements == [["Produit", "Stock initial", "Stock final"], ["A", "120", "80"], ["B", "40", "60"]]
    assert markdown.morceaux("**Contexte.** chez *Exemple*") == [("Contexte.", True, False), (" chez ", False, False), ("Exemple", False, True)]


def test_apercu_html_echappe_le_texte():
    html = str(markdown.en_html(EXEMPLE))
    assert "<h2>Contrôle · Les stocks</h2>" in html and "<strong>Contexte.</strong>" in html and "<em>Exemple SA</em>" in html
    assert "<ol><li>Calculez le stock moyen.</li>" in html and "<th>Stock initial</th>" in html
    assert "<script>" not in html and "&lt;script&gt;" in html


def test_word(tmp_path):
    document = docx.Document()
    markdown.vers_docx(document, EXEMPLE)
    chemin = tmp_path / "essai.docx"
    document.save(chemin)
    relu = docx.Document(chemin)
    textes = [p.text for p in relu.paragraphs]
    assert "Contrôle · Les stocks" in textes and "Calculez le stock moyen." in textes
    assert relu.tables[0].cell(1, 1).text == "120"
    gras = [r.text for p in relu.paragraphs for r in p.runs if r.bold]
    assert "Contexte." in gras


def test_pdf(tmp_path):
    document = DocumentPDF("Essai")
    document.add_page()
    markdown.vers_pdf(document, EXEMPLE)
    chemin = tmp_path / "essai.pdf"
    document.output(str(chemin))
    texte = PdfReader(chemin).pages[0].extract_text()
    for attendu in ("Contrôle · Les stocks", "Contexte.", "Calculez le stock moyen.", "Stock initial", "[ ] Réponse 1"):
        assert attendu in texte, attendu
