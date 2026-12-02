"""Écran Générateur : demande, réglages, entreprise, aperçu et exports Word / PDF."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlmodel import Session

from ..db import obtenir_session
from ..dependances import exiger_demarrage
from ..modeles import Activite, DocumentGenere, Entreprise, Seance
from ..navigation import ECRANS
from ..services import entreprises as banque
from ..services import generateur as gen
from ..services import ia, markdown
from ..services.erreurs import ErreurSaisie
from ..web import page

router = APIRouter(prefix="/generateur", include_in_schema=False, dependencies=[Depends(exiger_demarrage)])

ECRAN = next(e for e in ECRANS if e.chemin == "/generateur")
MEDIAS = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "pdf": "application/pdf"}


def _formulaire(request: Request, session: Session, valeurs: dict, erreur: str | None = None, status_code: int = 200):
    return page(
        request,
        "generateur/page.html",
        {
            "ecran": ECRAN, "valeurs": valeurs, "erreur": erreur, "types": gen.TYPES, "formats": gen.FORMATS,
            "durees": gen.DUREES, "baremes": gen.BAREMES, "modes": gen.MODES_ENTREPRISE, "sources": gen.options_sources(session, str(valeurs.get("source") or "")),
            "entreprises": banque.lister(session), "documents": gen.lister(session, 8), "resume": gen.resume,
            "date_courte": gen.date_courte,
        },  # fmt: skip
        status_code=status_code,
    )


@router.get("", response_class=HTMLResponse)
def generateur(
    request: Request,
    demande: str = "",
    source: str = "",
    entreprise: int | None = None,
    type: str = "controle",
    session: Session = Depends(obtenir_session),
):
    valeurs = {"texte": demande[:4000], "source": source, "type": type if type in gen.TYPES else "controle", "format": "situation",
               "duree_min": 60, "bareme": "20", "mode_entreprise": "reelle", "corrige": True}  # fmt: skip
    choisie = session.get(Entreprise, entreprise) if entreprise else None
    if choisie is None:
        choisie = next((e for e in banque.lister(session) if e.fil_rouge), None)  # l'entreprise fil rouge par défaut
    if choisie is not None:
        valeurs.update(mode_entreprise="reelle" if choisie.reelle else "fictive", entreprise_id=choisie.id)
    return _formulaire(request, session, valeurs)


@router.post("", response_class=HTMLResponse)
def generer(
    request: Request,
    texte: str = Form(""),
    type: str = Form("controle"),
    source: str = Form(""),
    format: str = Form("situation"),
    duree_min: int = Form(60),
    bareme: str = Form("20"),
    mode_entreprise: str = Form("reelle"),
    entreprise_reelle: str = Form(""),
    entreprise_fictive: str = Form(""),
    entreprise_nom: str = Form(""),
    corrige: str = Form(""),
    deux_sujets: str = Form(""),
    adaptee: str = Form(""),
    session: Session = Depends(obtenir_session),
):
    entreprise_id = entreprise_reelle if mode_entreprise == "reelle" else entreprise_fictive if mode_entreprise == "fictive" else ""
    demande = gen.Demande(
        texte=texte, type=type, source=source, format=format, duree_min=duree_min, bareme=bareme, mode_entreprise=mode_entreprise,
        entreprise_id=int(entreprise_id) if entreprise_id.isdigit() else None, entreprise_nom=entreprise_nom,
        corrige=bool(corrige), deux_sujets=bool(deux_sujets), adaptee=bool(adaptee),
    )  # fmt: skip
    try:
        document = gen.generer(session, request.app.state.emplacements, demande)
    except (ErreurSaisie, ia.ErreurIA) as probleme:
        session.rollback()
        valeurs = {**demande.__dict__, "entreprise_id": demande.entreprise_id}
        return _formulaire(request, session, valeurs, str(probleme), 400)
    return RedirectResponse(f"/generateur/documents/{document.id}?ok=document_genere", status_code=303)


def _document(session: Session, identifiant: int) -> DocumentGenere:
    document = session.get(DocumentGenere, identifiant)
    if document is None:
        raise HTTPException(status_code=404)
    return document


@router.get("/documents/{identifiant}", response_class=HTMLResponse)
def detail(request: Request, identifiant: int, vue: str = "sujet", session: Session = Depends(obtenir_session)):
    document = _document(session, identifiant)
    parties = [(code, libelle, texte) for code, libelle, texte in (
        ("sujet", "Sujet A" if document.contenu_b else "Sujet", document.contenu), ("sujet_b", "Sujet B", document.contenu_b),
        ("adapte", "Version adaptée", document.adapte), ("corrige", "Corrigé", document.corrige),
    ) if texte]  # fmt: skip
    choisie = next((p for p in parties if p[0] == vue), parties[0] if parties else None)
    return page(
        request,
        "generateur/document.html",
        {
            "ecran": ECRAN, "document": document, "parties": parties, "choisie": choisie, "apercu": markdown.en_html(choisie[2]) if choisie else "",
            "resume": gen.resume(document), "date_courte": gen.date_courte,
            "activite": session.get(Activite, document.activite_id) if document.activite_id else None,
            "seance": session.get(Seance, document.seance_id) if document.seance_id else None,
            "entreprise": session.get(Entreprise, document.entreprise_id) if document.entreprise_id else None,
        },  # fmt: skip
    )


@router.post("/documents/{identifiant}/export")
def exporter(request: Request, identifiant: int, format: str = Form("pdf"), partie: str = Form("sujet"), session: Session = Depends(obtenir_session)):
    document = _document(session, identifiant)
    try:
        chemin = gen.exporter(session, request.app.state.emplacements, document, partie, format)
    except ErreurSaisie as probleme:
        raise HTTPException(status_code=400, detail=str(probleme)) from probleme
    return FileResponse(chemin, media_type=MEDIAS[format], filename=chemin.name)


@router.post("/documents/{identifiant}/supprimer")
def supprimer(identifiant: int, session: Session = Depends(obtenir_session)):
    session.delete(_document(session, identifiant))
    session.commit()
    return RedirectResponse("/generateur?ok=document_supprime", status_code=303)
