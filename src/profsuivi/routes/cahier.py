"""Écran Cahier de textes : séances à valider, événements hors emploi du temps, historique, récap PDF."""

from datetime import date
from itertools import groupby
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from sqlmodel import Session

from ..db import obtenir_session
from ..dependances import annee_courante, exiger_demarrage
from ..modeles import AnneeScolaire, Classe, Etablissement, EvenementHorsEDT, OccurrenceSeance
from ..navigation import ECRANS
from ..services import cahier
from ..services import calendrier as cal
from ..services import etablissements as etabs
from ..services import exports
from ..services.erreurs import ErreurSaisie
from ..web import page

router = APIRouter(prefix="/cahier-de-textes", include_in_schema=False, dependencies=[Depends(exiger_demarrage)])

ECRAN = next(e for e in ECRANS if e.chemin == "/cahier-de-textes")


def _aller(chemin: str) -> RedirectResponse:
    return RedirectResponse(chemin, status_code=303)


def _url(etablissement: Etablissement | None, ancre: str = "", **parametres) -> str:
    valeurs = {"etablissement": etablissement.id if etablissement else "", **parametres}
    requete = urlencode({k: v for k, v in valeurs.items() if v not in ("", None)})
    return f"/cahier-de-textes?{requete}" + (f"#{ancre}" if ancre else "")


def _etablissement(session: Session, annee: AnneeScolaire, identifiant: str | int | None) -> Etablissement | None:
    liste = etabs.lister(session, annee)
    for etablissement in liste:
        if str(etablissement.id) == str(identifiant):
            return etablissement
    return liste[0] if liste else None


def _exiger_etablissement(session: Session, annee: AnneeScolaire, identifiant: int | str) -> Etablissement:
    etablissement = etabs.obtenir(session, annee, int(identifiant)) if str(identifiant).isdigit() else None
    if etablissement is None:
        raise HTTPException(status_code=404)
    return etablissement


def _occurrence(session: Session, annee: AnneeScolaire, identifiant: int) -> tuple[OccurrenceSeance, Etablissement]:
    occurrence = session.get(OccurrenceSeance, identifiant)
    classe = session.get(Classe, occurrence.classe_id) if occurrence else None
    etablissement = etabs.obtenir(session, annee, classe.etablissement_id) if classe else None
    if etablissement is None:
        raise HTTPException(status_code=404)
    return occurrence, etablissement


def _contexte_carte(session: Session, etablissement: Etablissement, occurrence: OccurrenceSeance, cache: dict | None = None) -> dict:
    """Ce qu'il faut pour afficher la carte de pointage d'une séance (_pointage.html)."""
    cache = cache if cache is not None else {}
    if occurrence.classe_id not in cache:
        cache[occurrence.classe_id] = cahier.options_seances(session, session.get(Classe, occurrence.classe_id))
    choix = cahier.choix_de(occurrence) if occurrence.statut == cahier.FAITE else cahier.proposition(session, occurrence)
    return {
        "occurrence": occurrence,
        "options": cache[occurrence.classe_id],
        "choix": choix,
        "pour_occurrence": cahier.libelles_pour(etablissement).get((occurrence.classe_id, occurrence.groupe_id), ""),
        "couleur": cal.couleur_creneau(occurrence, {c.id: c for c in etablissement.classes}),
    }


def _contexte_heures(session: Session, annee: AnneeScolaire, etablissement: Etablissement) -> dict:
    heures = cahier.heures_etablissement(session, etablissement)
    prevu = cal.bilan_etablissement(session, annee, etablissement).prevu
    return {
        "heures": heures,
        "prevu": prevu,
        "pct_heures": min(100.0, 100 * heures.total / prevu) if prevu else 0.0,
        "libelles_cles": {**cal.libelles_cles(etablissement), "autre": "Sans classe précise"},
    }


def _afficher(
    request: Request,
    session: Session,
    annee: AnneeScolaire,
    etablissement: Etablissement | None,
    pour: str = cahier.TOUS,
    mois: str = "",
    erreur: str | None = None,
    erreur_occurrence: tuple[int, str] | None = None,
    valeurs: dict | None = None,
    status_code: int = 200,
):
    cahier.synchroniser(session, annee)
    contexte = {
        "ecran": ECRAN, "annee": annee, "etablissements": etabs.lister(session, annee), "etablissement": etablissement,
        "erreur": erreur, "valeurs": valeurs or {}, "types_evenement": cahier.TYPES_EVENEMENT, "aujourd_hui": date.today(),
    }  # fmt: skip
    if etablissement is not None:
        choix_pour = cal.choix_pour(etablissement)
        if pour not in dict(choix_pour):
            pour = cahier.TOUS
        mois_possibles = cahier.mois_disponibles(session, etablissement)
        if mois not in mois_possibles and mois != cahier.TOUS:
            mois = mois_possibles[0]
        cache: dict = {}
        a_valider = cahier.occurrences(session, etablissement, [cahier.A_VALIDER])
        cartes = []
        for occurrence in a_valider:
            carte = _contexte_carte(session, etablissement, occurrence, cache)
            if erreur_occurrence and erreur_occurrence[0] == occurrence.id:
                carte["erreur_carte"] = erreur_occurrence[1]
            cartes.append(carte)
        debut, fin = cahier.bornes_mois(mois) if mois != cahier.TOUS else (None, None)
        historique = list(reversed(cahier.occurrences(session, etablissement, [cahier.FAITE, cahier.ANNULEE], debut, fin, pour)))
        contexte.update(
            _contexte_heures(session, annee, etablissement),
            cartes_par_jour=[(jour, list(liste)) for jour, liste in groupby(cartes, key=lambda c: c["occurrence"].date_seance)],
            nombre_a_valider=len(a_valider),
            choix_pour=choix_pour,
            pour=pour,
            mois=mois,
            mois_possibles=mois_possibles,
            nom_mois=cahier.nom_mois,
            historique=historique,
            heures_filtre=cahier.heures_etablissement(session, etablissement, debut, fin, pour),
            evenements=list(reversed(cahier.evenements(session, etablissement))),
            noms=cahier.libelles_pour(etablissement),
            libelle_evenement=cahier.libelle_evenement,
            fait=lambda o: cahier.ce_qui_a_ete_fait(session, o),
        )
    return page(request, "cahier/page.html", {**contexte, **_fonctions()}, status_code=status_code)


def _fonctions() -> dict:
    return {
        "jour_long": cahier.jour_long, "jour_court": cahier.jour_court, "horaires": cahier.horaires,
        "duree_occurrence": cahier.duree, "libelle_etat": cahier.libelle_etat, "avancements": cahier.AVANCEMENTS,
        "motifs": cahier.MOTIFS, "statuts": cahier.STATUTS,
    }  # fmt: skip


@router.get("", response_class=HTMLResponse)
def cahier_de_textes(
    request: Request,
    etablissement: str | None = None,
    pour: str = cahier.TOUS,
    mois: str = "",
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    return _afficher(request, session, annee, _etablissement(session, annee, etablissement), pour, mois)


# --- Pointage d'une séance ----------------------------------------------------------


@router.get("/seances/{identifiant}", response_class=HTMLResponse)
def detail(
    request: Request,
    identifiant: int,
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    occurrence, etablissement = _occurrence(session, annee, identifiant)
    return _page_detail(request, session, annee, occurrence, etablissement)


def _page_detail(request, session, annee, occurrence, etablissement, erreur: str | None = None, status_code: int = 200):
    return page(
        request,
        "cahier/seance.html",
        {"ecran": ECRAN, "annee": annee, "etablissement": etablissement, **_contexte_carte(session, etablissement, occurrence),
         "erreur_carte": erreur, "page_detail": True, **_fonctions()},  # fmt: skip
        status_code=status_code,
    )


@router.post("/seances/{identifiant}", response_class=HTMLResponse)
def pointer(
    request: Request,
    identifiant: int,
    statut: str = Form(""),
    choix: str = Form(""),
    avancement: str = Form(cahier.ENTIER),
    resume: str = Form(""),
    motif: str = Form(""),
    precision: str = Form(""),
    retour: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    occurrence, etablissement = _occurrence(session, annee, identifiant)
    htmx = request.headers.get("HX-Request") == "true"
    try:
        if statut == cahier.FAITE:
            cahier.marquer_faite(session, occurrence, choix, avancement, resume)
        elif statut == cahier.ANNULEE:
            cahier.marquer_annulee(session, occurrence, motif, precision)
        else:
            raise ErreurSaisie("Choisis « Faite » ou « Annulée ».", "statut")
    except ErreurSaisie as probleme:
        session.rollback()
        occurrence, etablissement = _occurrence(session, annee, identifiant)
        if htmx:  # HTMX n'affiche pas les réponses 4xx : l'erreur revient avec le statut 200
            contexte = {**_contexte_carte(session, etablissement, occurrence), "erreur_carte": str(probleme), **_fonctions()}
            contexte.update(statut_choisi=statut, choix=choix, avancement_choisi=avancement, resume_saisi=resume, motif_choisi=motif)
            return page(request, "cahier/_pointage.html", contexte)
        if retour == "detail":
            return _page_detail(request, session, annee, occurrence, etablissement, str(probleme), 400)
        return _afficher(request, session, annee, etablissement, erreur_occurrence=(occurrence.id, str(probleme)), status_code=400)
    if htmx:
        return page(
            request,
            "cahier/_pointee.html",
            {"occurrence": occurrence, "etablissement": etablissement, "nombre_a_valider": len(cahier.occurrences(session, etablissement, [cahier.A_VALIDER])),
             "nombre_menu": cahier.nombre_a_valider(session, annee),
             "pour_occurrence": cahier.libelles_pour(etablissement).get((occurrence.classe_id, occurrence.groupe_id), ""),
             **_contexte_heures(session, annee, etablissement), **_fonctions()},  # fmt: skip
        )
    return _aller(_url(etablissement, "a-valider", ok="seance_pointee"))


@router.post("/seances/{identifiant}/remettre")
def remettre(identifiant: int, session: Session = Depends(obtenir_session), annee: AnneeScolaire = Depends(annee_courante)):
    occurrence, etablissement = _occurrence(session, annee, identifiant)
    cahier.remettre_a_valider(session, occurrence)
    return _aller(_url(etablissement, "a-valider", ok="seance_a_valider"))


# --- Événements hors emploi du temps ------------------------------------------------


@router.post("/evenements", response_class=HTMLResponse)
def ajouter_evenement(
    request: Request,
    etablissement: str = Form(""),
    type: str = Form("autre"),
    date_evenement: str = Form(""),
    duree: str = Form(""),
    compte: str = Form(""),
    pour: str = Form(""),
    note: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisi = _exiger_etablissement(session, annee, etablissement)
    try:
        cahier.ajouter_evenement(session, choisi, type_=type, jour=date_evenement, duree=duree, compte=bool(compte), note=note, pour=pour)
    except ErreurSaisie as probleme:
        session.rollback()
        valeurs = {"type": type, "date_evenement": date_evenement, "duree": duree, "compte": bool(compte), "pour": pour, "note": note}
        return _afficher(request, session, annee, choisi, erreur=str(probleme), valeurs=valeurs, status_code=400)
    return _aller(_url(choisi, "evenements", ok="evenement_ajoute"))


@router.post("/evenements/{identifiant}/supprimer")
def supprimer_evenement(identifiant: int, session: Session = Depends(obtenir_session), annee: AnneeScolaire = Depends(annee_courante)):
    evenement = session.get(EvenementHorsEDT, identifiant)
    etablissement = etabs.obtenir(session, annee, evenement.etablissement_id) if evenement else None
    if etablissement is None:
        raise HTTPException(status_code=404)
    session.delete(evenement)
    session.commit()
    return _aller(_url(etablissement, "evenements", ok="evenement_supprime"))


# --- Récapitulatif mensuel ----------------------------------------------------------


@router.post("/recap", response_class=HTMLResponse)
def recap(
    request: Request,
    etablissement: str = Form(""),
    mois: str = Form(""),
    pour: str = Form(cahier.TOUS),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_courante),
):
    choisi = _exiger_etablissement(session, annee, etablissement)
    if pour not in dict(cal.choix_pour(choisi)):
        pour = cahier.TOUS
    try:
        cahier.bornes_mois(mois)
    except ErreurSaisie as probleme:
        return _afficher(request, session, annee, choisi, erreur=str(probleme), status_code=400)
    chemin = exports.recap_mensuel(session, request.app.state.emplacements, annee, choisi, mois, pour)
    return FileResponse(chemin, media_type="application/pdf", filename=chemin.name)
