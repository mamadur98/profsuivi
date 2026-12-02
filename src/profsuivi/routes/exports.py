"""Exports PDF : bilan combiné (tableau de bord) et export de chaque écran, tels qu'affichés."""

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse
from sqlmodel import Session

from ..db import obtenir_session
from ..dependances import annee_affichee, exiger_demarrage
from ..modeles import AnneeScolaire
from ..services import bilan, cahier, tableau
from ..services import etablissements as etabs
from ..services.pdf import lister_exports

router = APIRouter(prefix="/exports", include_in_schema=False, dependencies=[Depends(exiger_demarrage)])


def _pdf(chemin):
    return FileResponse(chemin, media_type="application/pdf", filename=chemin.name)


def _vue(session: Session, annee: AnneeScolaire, code: str) -> tableau.Vue:
    vue = tableau.lire_vue(etabs.classes_de_l_annee(session, annee), code)
    if vue is None:
        raise HTTPException(status_code=404)
    return vue


def _etablissement(session: Session, annee: AnneeScolaire, identifiant: str):
    etablissement = etabs.obtenir(session, annee, int(identifiant)) if identifiant.isdigit() else None
    if etablissement is None:
        raise HTTPException(status_code=404)
    return etablissement


@router.post("/bilan")
def exporter_bilan(
    request: Request,
    vue: str = Form(""),
    parties: list[str] = Form(default_factory=list),
    periode: str = Form("remplacement"),
    debut: str = Form(""),
    fin: str = Form(""),
    modele: str = Form("complet"),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_affichee),
):
    _vue(session, annee, vue)
    reglages = bilan.Reglages(vue=vue, parties=parties, periode=periode, debut=debut, fin=fin, modele=modele)
    return _pdf(bilan.bilan(session, request.app.state.emplacements, annee, reglages))


@router.post("/suivi")
def exporter_suivi(
    request: Request,
    classe: str = Form(""),
    vue: str = Form("classe"),
    bloc: str = Form("tous"),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_affichee),
):
    code = f"g:{vue}" if vue.isdigit() else f"c:{classe}"
    choisie = _vue(session, annee, code)
    if str(choisie.classe.id) != classe:
        raise HTTPException(status_code=404)
    return _pdf(bilan.export_suivi(session, request.app.state.emplacements, annee, choisie, bloc))


@router.post("/cahier")
def exporter_cahier(
    request: Request,
    etablissement: str = Form(""),
    pour: str = Form(cahier.TOUS),
    mois: str = Form(cahier.TOUS),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_affichee),
):
    choisi = _etablissement(session, annee, etablissement)
    try:
        cahier.bornes_mois(mois) if mois != cahier.TOUS else None
    except ValueError:
        mois = cahier.TOUS
    return _pdf(bilan.export_cahier(session, request.app.state.emplacements, choisi, pour, mois))


@router.post("/calendrier")
def exporter_calendrier(
    request: Request,
    etablissement: str = Form(""),
    session: Session = Depends(obtenir_session),
    annee: AnneeScolaire = Depends(annee_affichee),
):
    choisi = _etablissement(session, annee, etablissement)
    return _pdf(bilan.export_calendrier(session, request.app.state.emplacements, annee, choisi))


@router.get("/fichiers/{nom}")
def telecharger(request: Request, nom: str):
    for chemin in lister_exports(request.app.state.emplacements, nombre=1000):
        if chemin.name == nom:
            return _pdf(chemin)
    raise HTTPException(status_code=404)
