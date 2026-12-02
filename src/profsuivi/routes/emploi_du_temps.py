"""Écrans Emploi du temps (créneaux, semaines A/B) et Calendrier & stages (périodes, vacances, heures prévues)."""

from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session

from ..db import obtenir_session
from ..dependances import annee_courante, exiger_demarrage
from ..modeles import AnneeScolaire, Classe, Creneau, Etablissement, JourSansCours, Periode
from ..navigation import ECRANS
from ..services import assistants, ia
from ..services import calendrier as cal
from ..services import etablissements as etabs
from ..services.calendrier import choix_pour, couleur_creneau, libelles_cles
from ..services.erreurs import ErreurSaisie
from ..web import page

router = APIRouter(include_in_schema=False, dependencies=[Depends(exiger_demarrage)])

ECRAN_EDT = next(e for e in ECRANS if e.chemin == "/emploi-du-temps")
ECRAN_CALENDRIER = next(e for e in ECRANS if e.chemin == "/calendrier")


def _aller(chemin: str) -> RedirectResponse:
    return RedirectResponse(chemin, status_code=303)


def _etablissement(session: Session, annee: AnneeScolaire, identifiant: str | int | None) -> Etablissement | None:
    liste = etabs.lister(session, annee)
    for etablissement in liste:
        if str(etablissement.id) == str(identifiant):
            return etablissement
    return liste[0] if liste else None


def _exiger_etablissement(session: Session, annee: AnneeScolaire, identifiant: int) -> Etablissement:
    etablissement = etabs.obtenir(session, annee, identifiant)
    if etablissement is None:
        raise HTTPException(status_code=404)
    return etablissement


def lire_pour(etablissement: Etablissement, valeur: str) -> tuple[Classe, int | None]:
    genre, _, identifiant = (valeur or "").partition(":")
    for classe in etablissement.classes:
        if genre == "c" and str(classe.id) == identifiant:
            return classe, None
        for groupe in classe.groupes:
            if genre == "g" and str(groupe.id) == identifiant:
                return classe, groupe.id
    raise ErreurSaisie("Choisis pour quelle classe ou quel groupe.", "pour")


def _pour_de(creneau: Creneau) -> str:
    return f"g:{creneau.groupe_id}" if creneau.groupe_id else f"c:{creneau.classe_id}"


# --- Emploi du temps ----------------------------------------------------------------


def _afficher_edt(
    request: Request,
    session: Session,
    annee: AnneeScolaire,
    etablissement: Etablissement | None,
    semaine: str | None,
    erreur: str | None = None,
    valeurs: dict | None = None,
    status_code: int = 200,
):
    contexte = {"ecran": ECRAN_EDT, "annee": annee, "etablissements": etabs.lister(session, annee), "etablissement": etablissement}
    if etablissement is not None:
        alternance = etablissement.alternance_ab and etablissement.premiere_semaine_a is not None
        courante = cal.semaine_courante(session, annee, etablissement)
        if alternance and semaine not in ("A", "B"):
            semaine = courante or "A"
        if not alternance:
            semaine = None
        creneaux = cal.creneaux_etablissement(session, etablissement)
        visibles = [c for c in creneaux if semaine is None or c.semaine in ("AB", semaine)]
        classes = {c.id: c for c in etablissement.classes}
        contexte.update(
            alternance=alternance,
            semaine=semaine,
            semaine_courante=courante,
            jours=cal.JOURS,
            colonnes=[[c for c in visibles if c.jour == j] for j in range(5)],
            couleurs={c.id: couleur_creneau(c, classes) for c in creneaux},
            libelles_pour={code: libelle for code, libelle in choix_pour(etablissement)},
            pour_de=_pour_de,
            totaux=cal.totaux_semaine(creneaux, semaine),
            libelles_cles=libelles_cles(etablissement),
            choix_pour=choix_pour(etablissement),
            semaines=cal.SEMAINES,
            types=cal.TYPES_CRENEAU,
            heure=cal.ecrire_heure,
            duree_creneau=cal.duree_min,
        )
    contexte.update(erreur=erreur, valeurs=valeurs or {"jour": 0, "semaine": "AB", "type": "cours"})
    return page(request, "emploi_du_temps/semaine.html", contexte, status_code=status_code)


@router.get("/emploi-du-temps", response_class=HTMLResponse)
def emploi_du_temps(
    request: Request,
    etablissement: str | None = None,
    semaine: str | None = None,
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    return _afficher_edt(request, session, annee, _etablissement(session, annee, etablissement), semaine)


@router.post("/emploi-du-temps/creneaux", response_class=HTMLResponse)
def ajouter_creneau(
    request: Request,
    etablissement: int = Form(...),
    pour: str = Form(""),
    jour: int = Form(0),
    debut: str = Form(""),
    fin: str = Form(""),
    semaine: str = Form("AB"),
    type: str = Form("cours"),
    intitule: str = Form(""),
    salle: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisi = _exiger_etablissement(session, annee, etablissement)
    valeurs = {"pour": pour, "jour": jour, "debut": debut, "fin": fin, "semaine": semaine, "type": type, "intitule": intitule, "salle": salle}
    try:
        classe, groupe_id = lire_pour(choisi, pour)
        cal.enregistrer_creneau(
            session, Creneau(classe_id=classe.id, jour=0, heure_debut=cal.lire_heure("8h"), heure_fin=cal.lire_heure("9h")),
            classe=classe, groupe_id=groupe_id, jour=jour, debut=debut, fin=fin, semaine=semaine,
            type_=type, intitule=intitule, salle=salle,
        )  # fmt: skip
    except ErreurSaisie as probleme:
        session.rollback()
        return _afficher_edt(request, session, annee, choisi, semaine if semaine in "AB" else None, str(probleme), valeurs, 400)
    suite = f"&semaine={semaine}" if semaine in ("A", "B") else ""
    return _aller(f"/emploi-du-temps?etablissement={choisi.id}{suite}&ok=creneau_ajoute")


def _creneau(session: Session, annee: AnneeScolaire, identifiant: int) -> tuple[Creneau, Etablissement]:
    creneau = session.get(Creneau, identifiant)
    if creneau is None:
        raise HTTPException(status_code=404)
    classe = session.get(Classe, creneau.classe_id)
    etablissement = etabs.obtenir(session, annee, classe.etablissement_id) if classe else None
    if etablissement is None:
        raise HTTPException(status_code=404)
    return creneau, etablissement


@router.get("/emploi-du-temps/creneaux/{identifiant}", response_class=HTMLResponse)
def creneau_detail(
    request: Request,
    identifiant: int,
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
    erreur: str | None = None,
):
    creneau, etablissement = _creneau(session, annee, identifiant)
    return page(
        request,
        "emploi_du_temps/creneau.html",
        {
            "ecran": ECRAN_EDT, "creneau": creneau, "etablissement": etablissement, "jours": cal.JOURS,
            "choix_pour": choix_pour(etablissement), "pour": _pour_de(creneau), "semaines": cal.SEMAINES,
            "types": cal.TYPES_CRENEAU, "heure": cal.ecrire_heure, "alternance": etablissement.alternance_ab, "erreur": erreur,
        },  # fmt: skip
        status_code=400 if erreur else 200,
    )


@router.post("/emploi-du-temps/creneaux/{identifiant}", response_class=HTMLResponse)
def modifier_creneau(
    request: Request,
    identifiant: int,
    pour: str = Form(""),
    jour: int = Form(0),
    debut: str = Form(""),
    fin: str = Form(""),
    semaine: str = Form("AB"),
    type: str = Form("cours"),
    intitule: str = Form(""),
    salle: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    creneau, etablissement = _creneau(session, annee, identifiant)
    try:
        classe, groupe_id = lire_pour(etablissement, pour)
        cal.enregistrer_creneau(
            session, creneau, classe=classe, groupe_id=groupe_id, jour=jour, debut=debut, fin=fin,
            semaine=semaine, type_=type, intitule=intitule, salle=salle,
        )  # fmt: skip
    except ErreurSaisie as probleme:
        session.rollback()
        return creneau_detail(request, identifiant, session, annee, str(probleme))
    return _aller(f"/emploi-du-temps?etablissement={etablissement.id}&ok=creneau_modifie")


@router.post("/emploi-du-temps/creneaux/{identifiant}/supprimer")
def supprimer_creneau(identifiant: int, session: Session = Depends(obtenir_session), annee: AnneeScolaire = Depends(annee_courante)):
    creneau, etablissement = _creneau(session, annee, identifiant)
    session.delete(creneau)
    session.commit()
    return _aller(f"/emploi-du-temps?etablissement={etablissement.id}&ok=creneau_supprime")


@router.post("/emploi-du-temps/alternance", response_class=HTMLResponse)
def alternance(
    request: Request,
    etablissement: int = Form(...),
    active: str = Form(""),
    premiere_semaine_a: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisi = _exiger_etablissement(session, annee, etablissement)
    try:
        cal.configurer_alternance(session, choisi, bool(active), premiere_semaine_a)
    except ErreurSaisie as probleme:
        session.rollback()
        return _afficher_edt(request, session, annee, choisi, None, str(probleme), status_code=400)
    return _aller(f"/emploi-du-temps?etablissement={choisi.id}&ok=alternance_enregistree")


# --- Import depuis une photo (IA) ---------------------------------------------------


def _page_photo(request, session, annee, etablissement, lignes: list[dict], remarque: str = "", erreurs: dict | None = None, status_code: int = 200):
    return page(
        request,
        "emploi_du_temps/photo.html",
        {"ecran": ECRAN_EDT, "annee": annee, "etablissement": etablissement, "lignes": lignes, "remarque": remarque, "erreurs": erreurs or {},
         "jours": cal.JOURS, "semaines": cal.SEMAINES, "choix_pour": choix_pour(etablissement), "alternance": etablissement.alternance_ab},  # fmt: skip
        status_code=status_code,
    )


@router.post("/emploi-du-temps/photo", response_class=HTMLResponse)
def lire_photo(
    request: Request,
    etablissement: int = Form(...),
    photo: UploadFile | None = File(None),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisi = _exiger_etablissement(session, annee, etablissement)
    try:
        if photo is None or not photo.filename:
            raise ErreurSaisie("Choisis la photo de ton emploi du temps.")
        image = ia.bloc_image(photo.file.read(), photo.filename)
        lus, remarque = assistants.lire_photo_edt(request.app.state.emplacements, choisi, image)
    except (ErreurSaisie, ia.ErreurIA) as probleme:
        return _afficher_edt(request, session, annee, choisi, None, str(probleme), status_code=400)
    lignes = [
        {"garder": l.reconnu, "pour": l.pour, "jour": l.jour, "debut": l.debut, "fin": l.fin, "intitule": l.intitule,
         "salle": l.salle, "semaine": l.semaine, "lu": " · ".join(x for x in (l.classe_lue, l.groupe_lu) if x)}
        for l in lus
    ]  # fmt: skip
    return _page_photo(request, session, annee, choisi, lignes, remarque)


@router.post("/emploi-du-temps/photo/valider", response_class=HTMLResponse)
async def valider_photo(request: Request, session: Session = Depends(obtenir_session), annee: AnneeScolaire = Depends(annee_courante)):
    formulaire = await request.form()
    choisi = _exiger_etablissement(session, annee, int(str(formulaire.get("etablissement", "0")) or 0))
    lignes, erreurs = [], {}
    for i in range(min(int(str(formulaire.get("nombre", "0")) or 0), 200)):
        ligne = {cle: str(formulaire.get(f"l{i}_{cle}", "")) for cle in ("pour", "jour", "debut", "fin", "intitule", "salle", "semaine", "lu")}
        ligne["garder"] = bool(formulaire.get(f"l{i}_garder"))
        ligne["jour"] = int(ligne["jour"]) if ligne["jour"].isdigit() else 0
        lignes.append(ligne)
        if not ligne["garder"]:
            continue
        try:
            lire_pour(choisi, ligne["pour"])
            if cal.lire_heure(ligne["fin"]) <= cal.lire_heure(ligne["debut"]):
                raise ErreurSaisie("L'heure de fin doit être après l'heure de début.")
        except ErreurSaisie as probleme:
            erreurs[i] = str(probleme)
    if erreurs:
        return _page_photo(request, session, annee, choisi, lignes, erreurs=erreurs, status_code=400)
    nombre = 0
    for ligne in lignes:
        if not ligne["garder"]:
            continue
        classe, groupe_id = lire_pour(choisi, ligne["pour"])
        cal.enregistrer_creneau(
            session, Creneau(classe_id=classe.id, jour=0, heure_debut=cal.lire_heure("8h"), heure_fin=cal.lire_heure("9h")),
            classe=classe, groupe_id=groupe_id, jour=ligne["jour"], debut=ligne["debut"], fin=ligne["fin"], semaine=ligne["semaine"],
            type_="ap" if "ap" in ligne["intitule"].casefold().replace("/", " ").split() else "cours", intitule=ligne["intitule"], salle=ligne["salle"],
        )  # fmt: skip
        nombre += 1
    return _aller(f"/emploi-du-temps?etablissement={choisi.id}&ok=creneaux_importes")


# --- Calendrier & stages ------------------------------------------------------------


def _afficher_calendrier(
    request: Request, session: Session, annee: AnneeScolaire, etablissement: Etablissement | None,
    erreur: str | None = None, status_code: int = 200,
):  # fmt: skip
    contexte = {
        "ecran": ECRAN_CALENDRIER, "annee": annee, "etablissements": etabs.lister(session, annee),
        "etablissement": etablissement, "erreur": erreur, "zones": cal.ZONES,
        "sans_cours": cal.jours_sans_cours(session, annee), "feries": cal.feries_annee_scolaire(annee.libelle),
        "types_periode": cal.TYPES_PERIODE,
    }  # fmt: skip
    if etablissement is not None:
        debut, fin = cal.bornes_remplacement(session, annee, etablissement)
        bilan = cal.bilan_etablissement(session, annee, etablissement)
        contexte.update(
            debut=debut, fin=fin, bilan=bilan, periodes=cal.periodes_etablissement(session, etablissement),
            choix_pour=choix_pour(etablissement), libelles_cles=libelles_cles(etablissement),
            libelles_pour=dict(choix_pour(etablissement)), pour_de=lambda p: f"g:{p.groupe_id}" if p.groupe_id else f"c:{p.classe_id}",
            a_des_creneaux=bool(cal.creneaux_etablissement(session, etablissement)),
        )  # fmt: skip
    return page(request, "emploi_du_temps/calendrier.html", contexte, status_code=status_code)


@router.get("/calendrier", response_class=HTMLResponse)
def calendrier(
    request: Request,
    etablissement: str | None = None,
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    return _afficher_calendrier(request, session, annee, _etablissement(session, annee, etablissement))


@router.post("/calendrier/remplacement", response_class=HTMLResponse)
def remplacement(
    request: Request,
    etablissement: int = Form(...),
    date_debut: str = Form(""),
    date_fin: str = Form(""),
    fin_inconnue: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisi = _exiger_etablissement(session, annee, etablissement)
    try:
        etabs.modifier_periode(session, choisi, date_debut, date_fin, fin_inconnue=bool(fin_inconnue))
    except ErreurSaisie as probleme:
        session.rollback()
        return _afficher_calendrier(request, session, annee, choisi, str(probleme), 400)
    return _aller(f"/calendrier?etablissement={choisi.id}&ok=enregistre")


@router.post("/calendrier/periodes", response_class=HTMLResponse)
def ajouter_periode(
    request: Request,
    etablissement: int = Form(...),
    pour: str = Form(""),
    type: str = Form("pfmp"),
    libelle: str = Form(""),
    date_debut: str = Form(""),
    date_fin: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisi = _exiger_etablissement(session, annee, etablissement)
    try:
        classe, groupe_id = lire_pour(choisi, pour)
        cal.ajouter_periode(session, classe, groupe_id, type, libelle, date_debut, date_fin)
    except ErreurSaisie as probleme:
        session.rollback()
        return _afficher_calendrier(request, session, annee, choisi, str(probleme), 400)
    return _aller(f"/calendrier?etablissement={choisi.id}&ok=periode_ajoutee#periodes")


@router.post("/calendrier/periodes/{identifiant}/supprimer")
def supprimer_periode(identifiant: int, session: Session = Depends(obtenir_session), annee: AnneeScolaire = Depends(annee_courante)):
    periode = session.get(Periode, identifiant)
    classe = session.get(Classe, periode.classe_id) if periode else None
    etablissement = etabs.obtenir(session, annee, classe.etablissement_id) if classe else None
    if etablissement is None:
        raise HTTPException(status_code=404)
    session.delete(periode)
    session.commit()
    return _aller(f"/calendrier?etablissement={etablissement.id}&ok=periode_supprimee#periodes")


@router.post("/calendrier/vacances/importer", response_class=HTMLResponse)
def importer_vacances(
    request: Request,
    zone: str = Form(""),
    etablissement: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    try:
        nombre = cal.importer_vacances(session, annee, zone)
    except ErreurSaisie as probleme:
        session.rollback()
        return _afficher_calendrier(request, session, annee, _etablissement(session, annee, etablissement), str(probleme), 400)
    return _aller(f"/calendrier?etablissement={etablissement}&ok=vacances_importees&nombre={nombre}#vacances")


@router.post("/calendrier/vacances", response_class=HTMLResponse)
def ajouter_vacances(
    request: Request,
    etablissement: str = Form(""),
    libelle: str = Form(""),
    date_debut: str = Form(""),
    date_fin: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    try:
        cal.ajouter_jour_sans_cours(session, annee, libelle, date_debut, date_fin)
    except ErreurSaisie as probleme:
        session.rollback()
        return _afficher_calendrier(request, session, annee, _etablissement(session, annee, etablissement), str(probleme), 400)
    return _aller(f"/calendrier?etablissement={etablissement}&ok=vacances_ajoutees#vacances")


@router.post("/calendrier/vacances/{identifiant}/supprimer")
def supprimer_vacances(
    identifiant: int, etablissement: str = Form(""), session: Session = Depends(obtenir_session), annee: AnneeScolaire = Depends(annee_courante)
):
    ligne = session.get(JourSansCours, identifiant)
    if ligne is None or ligne.annee_id != annee.id:
        raise HTTPException(status_code=404)
    session.delete(ligne)
    session.commit()
    return _aller(f"/calendrier?etablissement={etablissement}&ok=vacances_supprimees#vacances")


def aujourd_hui() -> date:
    return date.today()
