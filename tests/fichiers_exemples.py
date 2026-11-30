"""Petits fichiers de cours d'exemple (Word, PowerPoint, PDF), créés à la volée pour les tests."""

import io


def docx(*paragraphes: str) -> bytes:
    import docx as python_docx

    document = python_docx.Document()
    for paragraphe in paragraphes:
        document.add_paragraph(paragraphe)
    tableau = document.add_table(rows=1, cols=2)
    tableau.rows[0].cells[0].text, tableau.rows[0].cells[1].text = "Cellule", "de tableau"
    flux = io.BytesIO()
    document.save(flux)
    return flux.getvalue()


def pptx(titre: str, notes: str = "") -> bytes:
    from pptx import Presentation

    presentation = Presentation()
    diapo = presentation.slides.add_slide(presentation.slide_layouts[1])
    diapo.shapes.title.text = titre
    if notes:
        diapo.notes_slide.notes_text_frame.text = notes
    flux = io.BytesIO()
    presentation.save(flux)
    return flux.getvalue()


def pdf(texte: str) -> bytes:
    """Un PDF minimal d'une page contenant le texte (ASCII)."""
    contenu = f"BT /F1 12 Tf 72 720 Td ({texte}) Tj ET".encode("ascii")
    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(contenu)).encode() + b" >>\nstream\n" + contenu + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    sortie = io.BytesIO()
    sortie.write(b"%PDF-1.4\n")
    positions = []
    for numero, objet in enumerate(objets, start=1):
        positions.append(sortie.tell())
        sortie.write(f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n")
    debut_xref = sortie.tell()
    sortie.write(f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode())
    for position in positions:
        sortie.write(f"{position:010d} 00000 n \n".encode())
    sortie.write(f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\nstartxref\n{debut_xref}\n%%EOF\n".encode())
    return sortie.getvalue()
