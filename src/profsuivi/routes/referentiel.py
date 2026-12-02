"""Écran Suivi du référentiel, et gestion des référentiels (installer, importer, exporter)."""

import json
from datetime import datetime
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlmodel import Session

from .. import format_fr
from ..db import obtenir_session
from ..dependances import annee_courante, exiger_demarrage
from ..modeles import Activite, AnneeScolaire, Classe, Referentiel
from ..navigation import ECRANS
from ..services import bibliotheque as biblio
from ..services import etablissements as etabs
from ..services import referentiel as refs
from ..services import assistants, ia, suivi
from ..services.erreurs import ErreurSaisie
from ..web import page

router = APIRouter(prefix="/referentiel", include_in_schema=False, dependencies=[Depends(exiger_demarrage)])

ECRAN = next(e for e in ECRANS if e.chemin == "/referentiel")


def _aller(chemin: str) -> RedirectResponse:
    return RedirectResponse(chemin, status_code=303)


def _url_suivi(classe_id: int | None, vue: str = suivi.VUE_CLASSE, bloc: str = "tous", **autres) -> str:
    parametres = {"classe": classe_id or "", "vue": vue, "bloc": bloc, **autres}
    return "/referentiel?" + urlencode({k: v for k, v in parametres.items() if v not in ("", None)})


def _classe(session: Session, annee: AnneeScolaire, identifiant: int | str | None) -> Classe | None:
    classes = etabs.classes_de_l_annee(session, annee)
    for classe in classes:
        if str(classe.id) == str(identifiant):
            return classe
    return classes[0] if classes else None


def _activite(referentiel: Referentiel, identifiant: int) -> Activite:
    for activite in suivi.activites(referentiel):
        if activite.id == identifiant:
            return activite
    raise HTTPException(status_code=404)


def _contexte_suivi(session: Session, classe: Classe, vue_param: str, bloc: str) -> dict:
    referentiel = session.get(Referentiel, classe.referentiel_id) if classe.referentiel_id else None
    groupe = suivi.groupe_de_la_vue(classe, vue_param)
    vue = suivi.VUE_CLASSE if groupe == suivi.VUE_CLASSE else groupe.id
    contexte = {
        "classe": classe,
        "referentiel": referentiel,
        "vue": str(vue),
        "vues": [(suivi.VUE_CLASSE, "Classe entière")] + [(str(g.id), g.nom) for g in classe.groupes],
        "bloc": bloc,
        "libelles": suivi.LIBELLES,
    }
    if referentiel is None:
        return contexte
    codes_blocs = [b.code for b in referentiel.blocs]
    if bloc not in codes_blocs:
        bloc = "tous"
    liste = suivi.activites(referentiel, None if bloc == "tous" else bloc)
    etats = suivi.etats(session, classe, vue, liste)
    contexte.update(
        bloc=bloc,
        blocs=codes_blocs,
        lignes=[(a, etats[a.id]) for a in liste],
        compteurs=suivi.compter(etats.values()),
        cours=biblio.seances_par_activite(session),
        portee="référentiel" if bloc == "tous" else bloc,
    )
    return contexte


@router.get("", response_class=HTMLResponse)
def ecran_suivi(
    request: Request,
    classe: str | None = None,
    vue: str = suivi.VUE_CLASSE,
    bloc: str = "tous",
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    classes = etabs.classes_de_l_annee(session, annee)
    choisie = _classe(session, annee, classe)
    contexte = {
        "ecran": ECRAN,
        "annee": annee,
        "classes": classes,
        "installes": refs.lister(session),
        "fournis": refs.fournis(),
    }
    if choisie is not None:
        contexte.update(_contexte_suivi(session, choisie, vue, bloc))
    return page(request, "referentiel/suivi.html", contexte)


def _modifier(
    request: Request,
    session: Session,
    annee: AnneeScolaire,
    classe_id: int,
    vue: str,
    bloc: str,
    activite_id: int,
    action,
):
    classe = _classe(session, annee, classe_id)
    if classe is None or classe.id != classe_id or classe.referentiel_id is None:
        raise HTTPException(status_code=404)
    referentiel = session.get(Referentiel, classe.referentiel_id)
    activite = _activite(referentiel, activite_id)
    groupe = suivi.groupe_de_la_vue(classe, vue)
    vue_effective = suivi.VUE_CLASSE if groupe == suivi.VUE_CLASSE else groupe.id
    action(session, classe, activite, vue_effective)
    if request.headers.get("HX-Request") != "true":
        return _aller(_url_suivi(classe.id, str(vue_effective), bloc))
    contexte = _contexte_suivi(session, classe, str(vue_effective), bloc)
    etat = suivi.etats(session, classe, vue_effective, [activite])[activite.id]
    return page(
        request,
        "referentiel/_modification.html",
        {**contexte, "activite": activite, "etat": etat, "oob_jauge": True},
    )


@router.post("/statut", response_class=HTMLResponse)
def changer_statut(
    request: Request,
    classe: int = Form(...),
    vue: str = Form(suivi.VUE_CLASSE),
    bloc: str = Form("tous"),
    activite: int = Form(...),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    return _modifier(request, session, annee, classe, vue, bloc, activite, suivi.faire_avancer)


@router.post("/evaluee", response_class=HTMLResponse)
def changer_evaluation(
    request: Request,
    classe: int = Form(...),
    vue: str = Form(suivi.VUE_CLASSE),
    bloc: str = Form("tous"),
    activite: int = Form(...),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    return _modifier(request, session, annee, classe, vue, bloc, activite, suivi.basculer_evaluation)


@router.post("/notes", response_class=HTMLResponse)
def enregistrer_notes(
    request: Request,
    classe: int = Form(...),
    notes_titulaire: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisie = _classe(session, annee, classe)
    if choisie is None or choisie.id != classe:
        raise HTTPException(status_code=404)
    choisie.notes_titulaire = notes_titulaire.strip()[:50_000]
    session.add(choisie)
    session.commit()
    if request.headers.get("HX-Request") == "true":
        return HTMLResponse(f'<span class="etat etat--ok">Enregistré à {format_fr.heure(datetime.now())}</span>')
    return _aller(_url_suivi(choisie.id, ok="enregistre"))


@router.post("/associer")
def associer(
    classe: int = Form(...),
    referentiel: int = Form(...),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisie = _classe(session, annee, classe)
    choix = session.get(Referentiel, referentiel)
    if choisie is None or choisie.id != classe or choix is None:
        raise HTTPException(status_code=404)
    refs.associer(session, choisie, choix)
    return _aller(_url_suivi(choisie.id, ok="referentiel_associe"))


# --- Analyse du texte du titulaire (IA) ---------------------------------------------


def _classe_exigee(session: Session, annee: AnneeScolaire, identifiant: int) -> Classe:
    choisie = _classe(session, annee, identifiant)
    if choisie is None or choisie.id != identifiant:
        raise HTTPException(status_code=404)
    return choisie


@router.post("/analyse", response_class=HTMLResponse)
def analyser(
    request: Request,
    classe: int = Form(...),
    vue: str = Form(suivi.VUE_CLASSE),
    bloc: str = Form("tous"),
    notes_titulaire: str = Form(""),
    fichier: UploadFile | None = File(None),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisie = _classe_exigee(session, annee, classe)
    emplacements = request.app.state.emplacements
    if notes_titulaire.strip():
        choisie.notes_titulaire = notes_titulaire.strip()[:50_000]
    groupe = suivi.groupe_de_la_vue(choisie, vue)
    vue_effective = suivi.VUE_CLASSE if groupe == suivi.VUE_CLASSE else groupe.id
    image = None
    try:
        if fichier is not None and fichier.filename:
            contenu = fichier.file.read()
            if ia.est_une_image(fichier.filename):
                image = ia.bloc_image(contenu, fichier.filename)
            else:
                texte = assistants.texte_du_fichier(emplacements, fichier.filename, contenu)
                ajout = f"--- {biblio.nom_sain(fichier.filename)} ---\n{texte.strip()}"
                choisie.notes_titulaire = (choisie.notes_titulaire + "\n\n" + ajout).strip()[:50_000]
        session.add(choisie)
        session.commit()
        analyse = assistants.analyser_titulaire(session, emplacements, choisie, vue_effective, choisie.notes_titulaire, image)
    except (ErreurSaisie, ia.ErreurIA) as probleme:
        session.rollback()
        contexte = {"ecran": ECRAN, "annee": annee, "classes": etabs.classes_de_l_annee(session, annee), "installes": refs.lister(session),
                    "fournis": refs.fournis(), "erreur_analyse": str(probleme)}  # fmt: skip
        contexte.update(_contexte_suivi(session, _classe_exigee(session, annee, classe), vue, bloc))
        return page(request, "referentiel/suivi.html", contexte, status_code=400)
    libelle_vue = "toute la classe" if vue_effective == suivi.VUE_CLASSE else f"le groupe {groupe.nom}"
    return page(
        request,
        "referentiel/analyse.html",
        {"ecran": ECRAN, "classe": choisie, "vue": str(vue_effective), "bloc": bloc, "analyse": analyse, "libelles": suivi.LIBELLES,
         "libelle_vue": libelle_vue, "avec_photo": image is not None},  # fmt: skip
    )


@router.post("/analyse/appliquer")
def appliquer_analyse(
    classe: int = Form(...),
    vue: str = Form(suivi.VUE_CLASSE),
    bloc: str = Form("tous"),
    appliquer: list[str] = Form(default_factory=list),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisie = _classe_exigee(session, annee, classe)
    groupe = suivi.groupe_de_la_vue(choisie, vue)
    vue_effective = suivi.VUE_CLASSE if groupe == suivi.VUE_CLASSE else groupe.id
    choix = []
    for valeur in appliquer:
        identifiant, _, reste = valeur.partition(":")
        statut, _, evaluee = reste.partition(":")
        if identifiant.isdigit():
            choix.append((int(identifiant), statut, evaluee == "1"))
    assistants.appliquer_analyse(session, choisie, vue_effective, choix)
    return _aller(_url_suivi(choisie.id, str(vue_effective), bloc, ok="suivi_mis_a_jour"))


# --- Gestion des référentiels -------------------------------------------------------


@router.get("/gestion", response_class=HTMLResponse)
def gestion(request: Request, session: Session = Depends(obtenir_session), erreur: str | None = None):
    installes = refs.lister(session)
    identifiants = {r.identifiant for r in installes}
    return page(
        request,
        "referentiel/gestion.html",
        {
            "ecran": ECRAN,
            "installes": [(r, refs.compter(r)) for r in installes],
            "a_installer": [f for f in refs.fournis() if f.identifiant not in identifiants],
            "erreur": erreur,
        },
        status_code=400 if erreur else 200,
    )


@router.post("/gestion/installer")
def installer_fourni(
    identifiant: str = Form(...),
    retour: str = Form("/referentiel/gestion"),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    try:
        referentiel = refs.installer_fourni(session, identifiant)
    except ErreurSaisie as erreur:
        raise HTTPException(status_code=400, detail=str(erreur)) from erreur
    refs.associer_aux_classes_sans_referentiel(session, etabs.classes_de_l_annee(session, annee), referentiel)
    retour = retour if retour.startswith("/") and not retour.startswith("//") else "/referentiel/gestion"
    separateur = "&" if "?" in retour else "?"
    return _aller(f"{retour}{separateur}ok=referentiel_installe")


@router.post("/gestion/importer", response_class=HTMLResponse)
def importer(
    request: Request,
    fichier: UploadFile | None = File(None),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    if fichier is None or not fichier.filename:
        return gestion(request, session, erreur="Choisis un fichier de référentiel (.json).")
    try:
        donnees = refs.lire(fichier.file.read(refs.TAILLE_MAX + 1))
        referentiel = refs.installer(session, donnees)
    except ErreurSaisie as erreur:
        session.rollback()
        return gestion(request, session, erreur=str(erreur))
    refs.associer_aux_classes_sans_referentiel(session, etabs.classes_de_l_annee(session, annee), referentiel)
    return _aller("/referentiel/gestion?ok=referentiel_installe")


@router.post("/gestion/importer-pdf", response_class=HTMLResponse)
def importer_pdf(request: Request, fichier: UploadFile | None = File(None), session: Session = Depends(obtenir_session)):
    try:
        if fichier is None or not fichier.filename:
            raise ErreurSaisie("Choisis le PDF du référentiel officiel.")
        donnees, raccourci = assistants.decouper_referentiel(request.app.state.emplacements, fichier.filename, fichier.file.read())
    except (ErreurSaisie, ia.ErreurIA) as erreur:
        return gestion(request, session, erreur=str(erreur))
    return _relecture(request, json.dumps(donnees, ensure_ascii=False, indent=2), raccourci=raccourci)


def _relecture(request: Request, texte: str, erreur: str | None = None, raccourci: bool = False, status_code: int = 200):
    resume = None
    if not erreur:
        try:
            donnees = refs.valider(json.loads(texte))
            activites = [a for b in donnees["blocs"] for a in b["activites"]]
            resume = {"blocs": len(donnees["blocs"]), "activites": len(activites), "competences": sum(len(a["competences"]) for a in activites)}
        except (ValueError, KeyError, TypeError):
            resume = None
    return page(
        request,
        "referentiel/relecture.html",
        {"ecran": ECRAN, "texte": texte, "erreur": erreur, "raccourci": raccourci, "resume": resume},
        status_code=status_code,
    )


@router.post("/gestion/importer-texte", response_class=HTMLResponse)
def importer_texte(
    request: Request,
    texte: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    try:
        referentiel = refs.installer(session, refs.lire(texte.encode("utf-8")))
    except ErreurSaisie as erreur:
        session.rollback()
        return _relecture(request, texte, str(erreur), status_code=400)
    refs.associer_aux_classes_sans_referentiel(session, etabs.classes_de_l_annee(session, annee), referentiel)
    return _aller("/referentiel/gestion?ok=referentiel_installe")


def _referentiel(session: Session, identifiant: int) -> Referentiel:
    referentiel = session.get(Referentiel, identifiant)
    if referentiel is None:
        raise HTTPException(status_code=404)
    return referentiel


@router.get("/gestion/{identifiant}", response_class=HTMLResponse)
def contenu(request: Request, identifiant: int, session: Session = Depends(obtenir_session)):
    referentiel = _referentiel(session, identifiant)
    return page(
        request,
        "referentiel/contenu.html",
        {
            "ecran": ECRAN,
            "referentiel": referentiel,
            "nombres": refs.compter(referentiel),
            "json": json,
        },
    )


@router.get("/gestion/{identifiant}/exporter")
def exporter(identifiant: int, session: Session = Depends(obtenir_session)) -> Response:
    referentiel = _referentiel(session, identifiant)
    contenu_json = json.dumps(refs.exporter(referentiel), ensure_ascii=False, indent=2)
    return Response(
        contenu_json.encode("utf-8"),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{refs.nom_fichier_export(referentiel)}"'},
    )


@router.post("/gestion/{identifiant}/supprimer")
def supprimer(identifiant: int, session: Session = Depends(obtenir_session)):
    refs.supprimer(session, _referentiel(session, identifiant))
    return _aller("/referentiel/gestion?ok=referentiel_supprime")
