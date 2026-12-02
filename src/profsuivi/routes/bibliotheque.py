"""Écran Bibliothèque de cours : mes séances (import, recherche, statuts) et ma méthodologie."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from ..db import obtenir_session
from ..dependances import exiger_demarrage
from ..modeles import Activite, Dossier, Fichier, Seance
from ..navigation import ECRANS
from ..services import assistants, ia
from ..services import bibliotheque as biblio
from ..services import methodologie as methodo
from ..services import referentiel as refs
from ..services.annee import annee_active
from ..services.erreurs import ErreurSaisie
from ..services.explorateur import ouvrir_dans_explorateur
from ..web import page

router = APIRouter(prefix="/bibliotheque", include_in_schema=False, dependencies=[Depends(exiger_demarrage)])

ECRAN = next(e for e in ECRANS if e.chemin == "/bibliotheque")


def _aller(chemin: str) -> RedirectResponse:
    return RedirectResponse(chemin, status_code=303)


def _entier(valeur: str | int | None) -> int | None:
    try:
        return int(valeur) if valeur not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _minutes(heures: str) -> int:
    try:
        return round(float((heures or "").replace(",", ".")) * 60)
    except ValueError as erreur:
        raise ErreurSaisie("La durée doit être un nombre d'heures (par exemple 2 ou 1,5).", "duree") from erreur


def _seance(session: Session, identifiant: int) -> Seance:
    seance = session.get(Seance, identifiant)
    if seance is None:
        raise HTTPException(status_code=404)
    return seance


def _fichier(session: Session, identifiant: int) -> Fichier:
    fichier = session.get(Fichier, identifiant)
    if fichier is None:
        raise HTTPException(status_code=404)
    return fichier


def _commun(session: Session) -> dict:
    return {
        "ecran": ECRAN,
        "options_activites": refs.options_activites(session),
        "dossiers": biblio.lister_dossiers(session),
        "libelle_dossier": biblio.libelle_dossier,
        "libelles_statut": biblio.LIBELLES_STATUT,
    }


# --- Mes séances --------------------------------------------------------------------


@router.get("", response_class=HTMLResponse)
def seances(
    request: Request,
    q: str = "",
    activite: str = "",
    dossier: str = "",
    session: Session = Depends(obtenir_session),
):
    annee = annee_active(session)
    groupes = biblio.rechercher(session, q, _entier(activite), _entier(dossier))
    toutes = [r.seance for g in groupes for d in g.dossiers for r in d.resultats]
    return page(
        request,
        "bibliotheque/seances.html",
        {
            **_commun(session),
            "onglet": "seances",
            "q": q,
            "activite": _entier(activite),
            "dossier": _entier(dossier),
            "groupes": groupes,
            "nombre": len(toutes),
            "cibles": {s.id: biblio.cibles(session, annee, s) for s in toutes},
            "statuts": {s.id: biblio.statuts(session, s) for s in toutes},
            "filtre_actif": bool(q or activite or dossier),
        },
    )


@router.get("/importer", response_class=HTMLResponse)
def formulaire_import(
    request: Request, activite: str = "", dossier: str = "", session: Session = Depends(obtenir_session)
):
    valeurs = {"activite": _entier(activite), "dossier": _entier(dossier) or "", "decoupage": "fichier", "duree": "2"}
    return page(request, "bibliotheque/importer.html", {**_commun(session), "valeurs": valeurs, "extensions": biblio.EXTENSIONS_ACCEPTEES})


@router.post("/importer", response_class=HTMLResponse)
def importer(
    request: Request,
    fichiers: list[UploadFile] = File(default_factory=list),
    activite: str = Form(""),
    dossier: str = Form(""),
    nouveau_numero: str = Form(""),
    nouveau_intitule: str = Form(""),
    decoupage: str = Form("fichier"),
    duree: str = Form("2"),
    titre: str = Form(""),
    session: Session = Depends(obtenir_session),
):
    emplacements = request.app.state.emplacements
    activite_id = _entier(activite)
    if activite_id and session.get(Activite, activite_id) is None:
        activite_id = None
    valeurs = {
        "activite": activite_id, "dossier": dossier, "nouveau_numero": nouveau_numero,
        "nouveau_intitule": nouveau_intitule, "decoupage": decoupage, "duree": duree, "titre": titre,
    }  # fmt: skip
    try:
        duree_min = _minutes(duree)
        envoyes = [(f.filename, f.file) for f in fichiers if f.filename]
        if not envoyes:
            raise ErreurSaisie("Choisis au moins un fichier.", "fichiers")
        for nom, _ in envoyes:
            biblio.type_de(nom)
        if dossier == "nouveau":
            choisi = biblio.creer_dossier(session, nouveau_numero, nouveau_intitule, activite_id)
        else:
            choisi = session.get(Dossier, _entier(dossier)) if _entier(dossier) else None
        crees = biblio.importer(
            session, emplacements, envoyes, activite_id, choisi, decoupage != "une", duree_min, titre
        )
    except ErreurSaisie as erreur:
        session.rollback()
        return page(
            request,
            "bibliotheque/importer.html",
            {**_commun(session), "valeurs": valeurs, "erreur": str(erreur), "extensions": biblio.EXTENSIONS_ACCEPTEES},
            status_code=400,
        )
    filtre = f"dossier={crees[0].dossier_id}" if crees[0].dossier_id else f"activite={crees[0].activite_id or ''}"
    return _aller(f"/bibliotheque?{filtre}&ok=cours_importes")


@router.get("/seances/{identifiant}", response_class=HTMLResponse)
def detail_seance(request: Request, identifiant: int, session: Session = Depends(obtenir_session)):
    seance = _seance(session, identifiant)
    return _afficher_seance(request, session, seance)


def _afficher_seance(request: Request, session: Session, seance: Seance, erreur: str | None = None, status_code: int = 200, proposition=None):
    annee = annee_active(session)
    activite = session.get(Activite, seance.activite_id) if seance.activite_id else None
    if proposition is not None and proposition.activite is not None:
        activite = proposition.activite
    from sqlmodel import select

    autres = [s for s in session.exec(select(Seance).order_by(Seance.dossier_id, Seance.numero)) if s.id != seance.id]
    return page(
        request,
        "bibliotheque/seance.html",
        {
            **_commun(session),
            "seance": seance,
            "activite": activite,
            "competences_liees": proposition.competences if proposition is not None else biblio.competences_de(session, seance),
            "proposition": proposition,
            "autres_seances": autres,
            "libelle_seance": biblio.libelle_seance,
            "cibles": biblio.cibles(session, annee, seance),
            "statuts": biblio.statuts(session, seance),
            "erreur": erreur,
        },
        status_code=status_code,
    )


@router.post("/seances/{identifiant}", response_class=HTMLResponse)
async def modifier_seance(request: Request, identifiant: int, session: Session = Depends(obtenir_session)):
    formulaire = await request.form()
    seance = _seance(session, identifiant)
    try:
        activite_id = _entier(formulaire.get("activite"))
        if activite_id and session.get(Activite, activite_id) is None:
            activite_id = None
        dossier_id = _entier(formulaire.get("dossier"))
        if dossier_id and session.get(Dossier, dossier_id) is None:
            dossier_id = None
        numero = _entier(formulaire.get("numero"))
        if numero is None:
            raise ErreurSaisie("Le numéro de séance doit être un nombre.", "numero")
        biblio.modifier_seance(
            session,
            seance,
            titre=str(formulaire.get("titre", "")),
            numero=numero,
            duree_min=_minutes(str(formulaire.get("duree", ""))),
            activite_id=activite_id,
            dossier_id=dossier_id,
            notes=str(formulaire.get("notes", "")),
            competence_ids=[i for i in (_entier(v) for v in formulaire.getlist("competences")) if i],
        )
    except ErreurSaisie as erreur:
        session.rollback()
        return _afficher_seance(request, session, _seance(session, identifiant), str(erreur), 400)
    return _aller(f"/bibliotheque/seances/{identifiant}?ok=seance_enregistree")


@router.post("/seances/{identifiant}/rattacher", response_class=HTMLResponse)
def rattacher(request: Request, identifiant: int, session: Session = Depends(obtenir_session)):
    seance = _seance(session, identifiant)
    referentiel = assistants.referentiel_pour(session, seance)
    try:
        if referentiel is None:
            raise ErreurSaisie("Installe d'abord un référentiel (écran Suivi du référentiel).")
        proposition = assistants.proposer_rattachement(session, request.app.state.emplacements, seance, referentiel)
    except (ErreurSaisie, ia.ErreurIA) as erreur:
        return _afficher_seance(request, session, seance, str(erreur), 400)
    return _afficher_seance(request, session, seance, proposition=proposition)


@router.post("/seances/{identifiant}/supprimer")
def supprimer_seance(request: Request, identifiant: int, session: Session = Depends(obtenir_session)):
    biblio.supprimer_seance(session, request.app.state.emplacements, _seance(session, identifiant))
    return _aller("/bibliotheque?ok=seance_supprimee")


@router.post("/seances/{identifiant}/fichiers", response_class=HTMLResponse)
def ajouter_fichiers(
    request: Request,
    identifiant: int,
    fichiers: list[UploadFile] = File(default_factory=list),
    session: Session = Depends(obtenir_session),
):
    seance = _seance(session, identifiant)
    envoyes = [(f.filename, f.file) for f in fichiers if f.filename]
    try:
        if not envoyes:
            raise ErreurSaisie("Choisis au moins un fichier.")
        for nom, _ in envoyes:
            biblio.type_de(nom)
        for nom, flux in envoyes:
            biblio.ajouter_fichier(session, request.app.state.emplacements, seance, nom, flux)
        session.commit()
    except ErreurSaisie as erreur:
        session.rollback()
        return _afficher_seance(request, session, _seance(session, identifiant), str(erreur), 400)
    return _aller(f"/bibliotheque/seances/{identifiant}?ok=fichiers_ajoutes")


@router.post("/seances/{identifiant}/statut", response_class=HTMLResponse)
def changer_statut(
    request: Request,
    identifiant: int,
    classe: int = Form(...),
    groupe: str = Form(""),
    retour: str = Form(""),
    session: Session = Depends(obtenir_session),
):
    seance = _seance(session, identifiant)
    groupe_id = _entier(groupe)
    cible = next(
        (c for c in biblio.cibles(session, annee_active(session), seance) if c.cle == (classe, groupe_id)), None
    )
    if cible is None:
        raise HTTPException(status_code=404)
    statut = biblio.faire_avancer(session, seance, classe, groupe_id)
    if request.headers.get("HX-Request") == "true":
        return page(
            request,
            "bibliotheque/_statut.html",
            {"seance": seance, "cible": cible, "statut": statut, "libelles_statut": biblio.LIBELLES_STATUT},
        )
    retour = retour if retour.startswith("/") and not retour.startswith("//") else "/bibliotheque"
    return _aller(retour)


# --- Fichiers -----------------------------------------------------------------------


@router.get("/fichiers/{identifiant}")
def telecharger(request: Request, identifiant: int, session: Session = Depends(obtenir_session)):
    fichier = _fichier(session, identifiant)
    chemin = biblio.chemin_absolu(request.app.state.emplacements, fichier)
    if not chemin.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(
        chemin, filename=fichier.nom, content_disposition_type="inline" if fichier.type == "pdf" else "attachment"
    )


@router.post("/fichiers/{identifiant}/ouvrir")
def ouvrir(request: Request, identifiant: int, retour: str = Form(""), session: Session = Depends(obtenir_session)):
    fichier = _fichier(session, identifiant)
    ouvrir_dans_explorateur(biblio.chemin_absolu(request.app.state.emplacements, fichier))
    return _aller(f"/bibliotheque/seances/{fichier.seance_id}")


@router.post("/fichiers/{identifiant}/supprimer")
def supprimer_fichier(request: Request, identifiant: int, session: Session = Depends(obtenir_session)):
    fichier = _fichier(session, identifiant)
    seance_id = fichier.seance_id
    biblio.supprimer_fichier(session, request.app.state.emplacements, fichier)
    return _aller(f"/bibliotheque/seances/{seance_id}?ok=fichier_supprime")


@router.post("/fichiers/{identifiant}/deplacer")
def deplacer_fichier(identifiant: int, seance: int = Form(...), session: Session = Depends(obtenir_session)):
    fichier = _fichier(session, identifiant)
    ancienne = fichier.seance_id
    biblio.deplacer_fichier(session, fichier, _seance(session, seance))
    return _aller(f"/bibliotheque/seances/{ancienne}?ok=fichier_deplace")


# --- Dossiers -----------------------------------------------------------------------


@router.post("/dossiers/{identifiant}")
def modifier_dossier(
    identifiant: int,
    numero: str = Form(""),
    intitule: str = Form(""),
    activite: str = Form(""),
    session: Session = Depends(obtenir_session),
):
    dossier = session.get(Dossier, identifiant)
    if dossier is None:
        raise HTTPException(status_code=404)
    activite_id = _entier(activite)
    try:
        biblio.modifier_dossier(session, dossier, numero, intitule, activite_id if activite_id and session.get(Activite, activite_id) else None)
    except ErreurSaisie as erreur:
        raise HTTPException(status_code=400, detail=str(erreur)) from erreur
    return _aller(f"/bibliotheque?dossier={identifiant}&ok=dossier_enregistre")


@router.post("/dossiers/{identifiant}/supprimer")
def supprimer_dossier(identifiant: int, session: Session = Depends(obtenir_session)):
    dossier = session.get(Dossier, identifiant)
    if dossier is None:
        raise HTTPException(status_code=404)
    try:
        biblio.supprimer_dossier(session, dossier)
    except ErreurSaisie as erreur:
        raise HTTPException(status_code=400, detail=str(erreur)) from erreur
    return _aller("/bibliotheque?ok=dossier_supprime")


# --- Ma méthodologie de cours -------------------------------------------------------


def _afficher_methodologie(request: Request, session: Session, methodologie: dict, erreur: str | None = None, status_code: int = 200):
    from sqlmodel import select

    toutes = list(session.exec(select(Seance).order_by(Seance.dossier_id, Seance.numero)))
    return page(
        request,
        "bibliotheque/methodologie.html",
        {
            **_commun(session),
            "onglet": "methodologie",
            "m": methodologie,
            "supports": methodo.SUPPORTS,
            "duree_totale": methodo.duree_totale(methodologie),
            "toutes_seances": toutes,
            "libelle_seance": biblio.libelle_seance,
            "modeles_max": methodo.MODELES_MAX,
            "erreur": erreur,
        },
        status_code=status_code,
    )


@router.get("/methodologie", response_class=HTMLResponse)
def methodologie(request: Request, session: Session = Depends(obtenir_session)):
    return _afficher_methodologie(request, session, methodo.lire(session))


@router.post("/methodologie", response_class=HTMLResponse)
async def enregistrer_methodologie(request: Request, session: Session = Depends(obtenir_session)):
    formulaire = await request.form()
    lignes = list(
        zip(
            formulaire.getlist("etape_titre"),
            formulaire.getlist("etape_duree"),
            formulaire.getlist("etape_description"),
            strict=False,
        )
    )
    try:
        donnees = methodo.preparer(
            str(formulaire.get("habitudes", "")),
            [str(s) for s in formulaire.getlist("supports")],
            [(str(t), str(d), str(x)) for t, d, x in lignes],
            [i for i in (_entier(v) for v in formulaire.getlist("modeles")) if i],
        )
        donnees["etapes"] = methodo.appliquer_action(donnees["etapes"], str(formulaire.get("action", "enregistrer")))
    except ErreurSaisie as erreur:
        brouillon = {
            "habitudes": formulaire.get("habitudes", ""),
            "supports": formulaire.getlist("supports"),
            "etapes": [{"titre": t, "duree_min": d, "description": x} for t, d, x in lignes if t or x],
            "modeles": [_entier(v) for v in formulaire.getlist("modeles")],
        }
        return _afficher_methodologie(request, session, brouillon, str(erreur), 400)
    methodo.enregistrer(session, donnees)
    return _aller("/bibliotheque/methodologie?ok=methodologie_enregistree")


# --- Documents générés --------------------------------------------------------------


@router.get("/documents", response_class=HTMLResponse)
def documents_generes(request: Request, session: Session = Depends(obtenir_session)):
    from ..services import generateur as gen

    documents = gen.lister(session)
    activites = {a.id: a for a in session.exec(select(Activite))}
    groupes: dict = {}
    for document in documents:
        groupes.setdefault(document.activite_id, []).append(document)
    ordre = sorted(groupes, key=lambda i: (i is None, activites[i].bloc_id if i in activites else 0, activites[i].ordre if i in activites else 0))
    return page(
        request,
        "bibliotheque/documents.html",
        {**_commun(session), "onglet": "documents", "groupes": [(activites.get(i), groupes[i]) for i in ordre],
         "resume": gen.resume, "date_courte": gen.date_courte},  # fmt: skip
    )


# --- Séance dans mon style (IA) -----------------------------------------------------


def _page_style(request: Request, session: Session, valeurs: dict, erreur: str | None = None, status_code: int = 200):
    from ..services import methodologie as methodo

    return page(
        request,
        "bibliotheque/style.html",
        {**_commun(session), "onglet": "methodologie", "valeurs": valeurs, "erreur": erreur,
         "seances": list(session.exec(select(Seance).order_by(Seance.activite_id, Seance.numero))), "libelle_seance": biblio.libelle_seance,
         "modeles": [s for s in (session.get(Seance, i) for i in methodo.lire(session)["modeles"]) if s]},  # fmt: skip
        status_code=status_code,
    )


@router.get("/style", response_class=HTMLResponse)
def formulaire_style(request: Request, seance: int | None = None, session: Session = Depends(obtenir_session)):
    remplacee = session.get(Seance, seance) if seance else None
    valeurs = {"mode": "remplacer" if remplacee else "nouvelle", "seance": remplacee.id if remplacee else None,
               "activite": remplacee.activite_id if remplacee else None}  # fmt: skip
    return _page_style(request, session, valeurs)


@router.post("/style", response_class=HTMLResponse)
def generer_style(
    request: Request,
    mode: str = Form("nouvelle"),
    activite: str = Form(""),
    seance: str = Form(""),
    consignes: str = Form(""),
    session: Session = Depends(obtenir_session),
):
    valeurs = {"mode": mode, "activite": _entier(activite), "seance": _entier(seance), "consignes": consignes}
    try:
        remplacee = session.get(Seance, valeurs["seance"]) if mode == "remplacer" and valeurs["seance"] else None
        if mode == "remplacer" and remplacee is None:
            raise ErreurSaisie("Choisis la séance à remplacer.")
        choisie = session.get(Activite, valeurs["activite"]) if valeurs["activite"] else None
        if choisie is None and remplacee is not None and remplacee.activite_id:
            choisie = session.get(Activite, remplacee.activite_id)
        if choisie is None:
            raise ErreurSaisie("Choisis l'activité de la séance.")
        creee = assistants.seance_dans_mon_style(session, request.app.state.emplacements, choisie, remplacee, consignes)
    except (ErreurSaisie, ia.ErreurIA) as erreur:
        session.rollback()
        return _page_style(request, session, valeurs, str(erreur), 400)
    return _aller(f"/bibliotheque/seances/{creee.id}?ok=seance_style")
