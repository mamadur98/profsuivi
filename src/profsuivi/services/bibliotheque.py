"""Bibliothèque de cours : import de fichiers, lecture du texte, séances, recherche, statuts."""

import re
import shutil
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

from sqlmodel import Session, select

from ..config import Emplacements
from ..modeles import (
    Activite,
    AnneeScolaire,
    Bloc,
    Classe,
    Competence,
    Dossier,
    Fichier,
    Groupe,
    Seance,
    SeanceCompetence,
    StatutSeance,
)
from .erreurs import ErreurSaisie
from .etablissements import classes_de_l_annee

SOUS_DOSSIER = "cours"
TAILLE_MAX = 100 * 1024 * 1024  # par fichier
TEXTE_MAX = 2_000_000
TYPES = {
    ".docx": "docx", ".doc": "doc", ".odt": "odt", ".rtf": "rtf",
    ".pdf": "pdf",
    ".pptx": "pptx", ".ppt": "ppt", ".odp": "odp",
    ".xlsx": "xlsx", ".xls": "xls", ".ods": "ods",
    ".txt": "txt", ".md": "txt",
    ".png": "image", ".jpg": "image", ".jpeg": "image",
}  # fmt: skip
TYPES_LISIBLES = {"docx", "pdf", "pptx", "txt"}
EXTENSIONS_ACCEPTEES = ",".join(sorted(TYPES))

A_FAIRE, EN_COURS, FAITE = "a_faire", "en_cours", "faite"
LIBELLES_STATUT = {A_FAIRE: "À faire", EN_COURS: "En cours", FAITE: "Faite"}
STATUT_SUIVANT = {A_FAIRE: EN_COURS, EN_COURS: FAITE, FAITE: A_FAIRE}


# --- Texte ----------------------------------------------------------------------------


def _caractere_normalise(caractere: str) -> str:
    decompose = unicodedata.normalize("NFKD", caractere)
    sans_accent = "".join(c for c in decompose if not unicodedata.combining(c)).lower()
    return " " if sans_accent.isspace() else sans_accent


def normaliser(texte: str) -> str:
    """Minuscules, sans accents : « Écrits professionnels » → « ecrits professionnels »."""
    return "".join(_caractere_normalise(c) for c in texte or "")


def extraire_texte(chemin: Path, type_: str) -> tuple[str, bool]:
    """Le texte d'un fichier de cours, et s'il a pu être lu."""
    if type_ not in TYPES_LISIBLES:
        return "", False
    try:
        if type_ == "docx":
            import docx

            document = docx.Document(str(chemin))
            morceaux = [p.text for p in document.paragraphs]
            for tableau in document.tables:
                for ligne in tableau.rows:
                    morceaux.append(" | ".join(cellule.text for cellule in ligne.cells))
        elif type_ == "pptx":
            from pptx import Presentation

            morceaux = []
            for numero, diapo in enumerate(Presentation(str(chemin)).slides, start=1):
                morceaux.append(f"--- Diapositive {numero} ---")
                for forme in diapo.shapes:
                    if forme.has_text_frame:
                        morceaux.append(forme.text_frame.text)
                    if getattr(forme, "has_table", False) and forme.has_table:
                        for ligne in forme.table.rows:
                            morceaux.append(" | ".join(cellule.text for cellule in ligne.cells))
                if diapo.has_notes_slide:
                    morceaux.append(diapo.notes_slide.notes_text_frame.text)
        elif type_ == "pdf":
            from pypdf import PdfReader

            lecteur = PdfReader(str(chemin))
            if lecteur.is_encrypted:
                lecteur.decrypt("")
            morceaux = [page.extract_text() or "" for page in lecteur.pages]
        else:
            morceaux = [chemin.read_text(encoding="utf-8", errors="replace")]
    except Exception:  # fichier abîmé ou protégé : on le garde, sans son texte
        return "", False
    texte = "\n".join(m.strip() for m in morceaux if m and m.strip())
    return texte[:TEXTE_MAX], True


def extrait(texte: str, mots: list[str], longueur: int = 160) -> str:
    """Un passage du texte autour du premier mot recherché trouvé."""
    if not texte:
        return ""
    normalise = normaliser(texte)
    positions = [normalise.find(m) for m in mots if m and normalise.find(m) >= 0]
    if not positions:
        return " ".join(texte[:longueur].split())
    debut = max(0, min(positions) - longueur // 3)
    passage = " ".join(texte[debut : debut + longueur].split())
    return ("… " if debut else "") + passage + " …"


# --- Fichiers -----------------------------------------------------------------------


def nom_sain(nom: str) -> str:
    """Le nom de fichier seul, sans caractère gênant (« ../a:b.docx » → « a_b.docx »)."""
    nom = re.split(r"[\\/]", nom or "")[-1]
    nom = "".join(c for c in nom if c.isprintable())
    nom = re.sub(r'[<>:"|?*]', "_", nom).strip(" .")
    if len(nom) > 120:
        racine, extension = Path(nom).stem, Path(nom).suffix
        nom = racine[: 120 - len(extension)] + extension
    return nom or "fichier"


def type_de(nom: str) -> str:
    type_ = TYPES.get(Path(nom).suffix.lower())
    if type_ is None:
        raise ErreurSaisie(
            f"« {nom_sain(nom)} » : ce type de fichier n'est pas pris en charge "
            "(Word, PDF, PowerPoint, tableur, texte ou image)."
        )
    return type_


def chemin_absolu(emplacements: Emplacements, fichier: Fichier) -> Path:
    chemin = (emplacements.fichiers / fichier.chemin).resolve()
    if emplacements.fichiers.resolve() not in chemin.parents:
        raise ErreurSaisie("Chemin de fichier invalide.")
    return chemin


def _copier(emplacements: Emplacements, nom: str, flux: BinaryIO) -> tuple[Path, int]:
    dossier = emplacements.fichiers / SOUS_DOSSIER / uuid4().hex
    dossier.mkdir(parents=True)
    cible = dossier / nom_sain(nom)
    taille = 0
    with cible.open("wb") as sortie:
        while bloc := flux.read(1024 * 1024):
            taille += len(bloc)
            if taille > TAILLE_MAX:
                sortie.close()
                shutil.rmtree(dossier, ignore_errors=True)
                raise ErreurSaisie(f"« {nom_sain(nom)} » dépasse {TAILLE_MAX // (1024 * 1024)} Mo.")
            sortie.write(bloc)
    return cible, taille


def ajouter_fichier(session: Session, emplacements: Emplacements, seance: Seance, nom: str, flux: BinaryIO) -> Fichier:
    type_ = type_de(nom)
    cible, taille = _copier(emplacements, nom, flux)
    texte, lu = extraire_texte(cible, type_)
    fichier = Fichier(
        seance_id=seance.id,
        nom=nom_sain(nom),
        chemin=cible.relative_to(emplacements.fichiers).as_posix(),
        type=type_,
        taille=taille,
        texte_extrait=texte,
        texte_normalise=normaliser(texte),
        texte_lu=lu,
    )
    session.add(fichier)
    return fichier


def _effacer_du_disque(emplacements: Emplacements, fichier: Fichier) -> None:
    try:
        chemin = chemin_absolu(emplacements, fichier)
    except ErreurSaisie:
        return
    chemin.unlink(missing_ok=True)
    try:
        chemin.parent.rmdir()  # le sous-dossier propre à ce fichier
    except OSError:
        pass


def supprimer_fichier(session: Session, emplacements: Emplacements, fichier: Fichier) -> None:
    _effacer_du_disque(emplacements, fichier)
    session.delete(fichier)
    session.commit()


def deplacer_fichier(session: Session, fichier: Fichier, seance: Seance) -> None:
    fichier.seance_id = seance.id
    session.add(fichier)
    session.commit()


# --- Dossiers -----------------------------------------------------------------------


def libelle_dossier(dossier: Dossier | None) -> str:
    if dossier is None:
        return "Sans dossier"
    numero = f"Dossier {dossier.numero}" if dossier.numero else ""
    return " · ".join(t for t in (numero, dossier.intitule) if t) or "Dossier sans nom"


def lister_dossiers(session: Session) -> list[Dossier]:
    return list(session.exec(select(Dossier).order_by(Dossier.numero, Dossier.intitule)))


def _texte_court(valeur: str, maximum: int = 120) -> str:
    return " ".join((valeur or "").split())[:maximum]


def creer_dossier(session: Session, numero: str, intitule: str, activite_id: int | None) -> Dossier:
    numero, intitule = _texte_court(numero, 40), _texte_court(intitule)
    if numero.lower().startswith("dossier "):
        numero = numero[8:].strip()
    if not numero and not intitule:
        raise ErreurSaisie("Indique le numéro ou l'intitulé du nouveau dossier.", "dossier")
    if numero:
        for autre in lister_dossiers(session):
            if autre.numero.casefold() == numero.casefold():
                raise ErreurSaisie(f"Le dossier {numero} existe déjà : choisis-le dans la liste.", "dossier")
    dossier = Dossier(numero=numero, intitule=intitule, activite_id=activite_id)
    session.add(dossier)
    session.commit()
    session.refresh(dossier)
    return dossier


def modifier_dossier(session: Session, dossier: Dossier, numero: str, intitule: str, activite_id: int | None) -> None:
    numero, intitule = _texte_court(numero, 40), _texte_court(intitule)
    if not numero and not intitule:
        raise ErreurSaisie("Le dossier doit garder un numéro ou un intitulé.", "dossier")
    for autre in lister_dossiers(session):
        if numero and autre.id != dossier.id and autre.numero.casefold() == numero.casefold():
            raise ErreurSaisie(f"Le dossier {numero} existe déjà.", "dossier")
    dossier.numero, dossier.intitule, dossier.activite_id = numero, intitule, activite_id
    session.add(dossier)
    session.commit()


def supprimer_dossier(session: Session, dossier: Dossier) -> None:
    if dossier.seances:
        raise ErreurSaisie("Ce dossier contient encore des séances : déplace-les ou supprime-les d'abord.")
    session.delete(dossier)
    session.commit()


# --- Séances ------------------------------------------------------------------------


def _prochain_numero(session: Session, dossier: Dossier | None, activite_id: int | None) -> int:
    requete = select(Seance)
    if dossier is not None:
        requete = requete.where(Seance.dossier_id == dossier.id)
    else:
        requete = requete.where(Seance.dossier_id.is_(None), Seance.activite_id == activite_id)
    numeros = [s.numero for s in session.exec(requete)]
    return max(numeros, default=0) + 1


def importer(
    session: Session,
    emplacements: Emplacements,
    fichiers: list[tuple[str, BinaryIO]],
    activite_id: int | None,
    dossier: Dossier | None,
    une_seance_par_fichier: bool,
    duree_min: int,
    titre: str = "",
) -> list[Seance]:
    """Crée les séances et y range les fichiers (copiés dans fichiers/cours/, texte lu)."""
    fichiers = [(nom, flux) for nom, flux in fichiers if nom]
    if not fichiers:
        raise ErreurSaisie("Choisis au moins un fichier.", "fichiers")
    for nom, _ in fichiers:
        type_de(nom)  # vérifie tous les types avant de copier quoi que ce soit
    if not 5 <= duree_min <= 600:
        raise ErreurSaisie("La durée d'une séance doit être comprise entre 5 minutes et 10 heures.", "duree")
    activite_id = activite_id or (dossier.activite_id if dossier else None)
    numero = _prochain_numero(session, dossier, activite_id)
    groupes = [[f] for f in fichiers] if une_seance_par_fichier else [fichiers]
    seances, ajoutes = [], []
    try:
        for paquet in groupes:
            nom_seance = _texte_court(titre) if (titre and not une_seance_par_fichier) else Path(nom_sain(paquet[0][0])).stem
            seance = Seance(
                dossier_id=dossier.id if dossier else None,
                activite_id=activite_id,
                numero=numero,
                titre=nom_seance,
                duree_min=duree_min,
            )
            session.add(seance)
            session.flush()
            for nom, flux in paquet:
                ajoutes.append(ajouter_fichier(session, emplacements, seance, nom, flux))
            seances.append(seance)
            numero += 1
        session.commit()
    except Exception:
        session.rollback()
        for fichier in ajoutes:
            _effacer_du_disque(emplacements, fichier)
        raise
    return seances


def modifier_seance(
    session: Session,
    seance: Seance,
    *,
    titre: str,
    numero: int,
    duree_min: int,
    activite_id: int | None,
    dossier_id: int | None,
    notes: str,
    competence_ids: Iterable[int],
) -> None:
    titre = _texte_court(titre, 200)
    if not titre:
        raise ErreurSaisie("Donne un titre à la séance.", "titre")
    if not 1 <= numero <= 999:
        raise ErreurSaisie("Le numéro de séance doit être compris entre 1 et 999.", "numero")
    if not 5 <= duree_min <= 600:
        raise ErreurSaisie("La durée doit être comprise entre 5 minutes et 10 heures.", "duree")
    seance.titre, seance.numero, seance.duree_min = titre, numero, duree_min
    seance.activite_id, seance.dossier_id = activite_id, dossier_id
    seance.notes = (notes or "").strip()[:20_000]
    session.add(seance)
    for lien in session.exec(select(SeanceCompetence).where(SeanceCompetence.seance_id == seance.id)):
        session.delete(lien)
    session.flush()
    if activite_id:
        valides = {c.id for c in session.exec(select(Competence).where(Competence.activite_id == activite_id))}
        for competence_id in set(competence_ids) & valides:
            session.add(SeanceCompetence(seance_id=seance.id, competence_id=competence_id))
    session.commit()


def competences_de(session: Session, seance: Seance) -> set[int]:
    return {l.competence_id for l in session.exec(select(SeanceCompetence).where(SeanceCompetence.seance_id == seance.id))}


def supprimer_seance(session: Session, emplacements: Emplacements, seance: Seance) -> None:
    for fichier in seance.fichiers:
        _effacer_du_disque(emplacements, fichier)
    session.delete(seance)
    session.commit()


def libelle_seance(seance: Seance) -> str:
    return f"Séance {seance.numero} · {seance.titre}"


# --- Recherche et arborescence ------------------------------------------------------


@dataclass
class Resultat:
    seance: Seance
    extrait: str = ""


@dataclass
class GroupeDossier:
    dossier: Dossier | None
    resultats: list[Resultat] = field(default_factory=list)


@dataclass
class GroupeActivite:
    activite: Activite | None
    dossiers: list[GroupeDossier] = field(default_factory=list)


def _texte_recherche(seance: Seance, activite: Activite | None, bloc: Bloc | None) -> str:
    morceaux = [seance.titre, seance.notes, f"seance {seance.numero}", libelle_dossier(seance.dossier)]
    if activite:
        morceaux += [activite.code, activite.intitule]
    if bloc:
        morceaux += [bloc.code, bloc.intitule]
    return normaliser(" ".join(morceaux)) + " " + " ".join(f.texte_normalise + " " + normaliser(f.nom) for f in seance.fichiers)


def rechercher(
    session: Session, texte: str = "", activite_id: int | None = None, dossier_id: int | None = None
) -> list[GroupeActivite]:
    """Les séances qui contiennent tous les mots cherchés, rangées par activité puis par dossier."""
    mots = normaliser(texte).split()
    requete = select(Seance)
    if activite_id:
        requete = requete.where(Seance.activite_id == activite_id)
    if dossier_id:
        requete = requete.where(Seance.dossier_id == dossier_id)
    activites = {a.id: a for a in session.exec(select(Activite))}
    blocs = {b.id: b for b in session.exec(select(Bloc))}
    resultats: list[Resultat] = []
    for seance in session.exec(requete):
        activite = activites.get(seance.activite_id)
        bloc = blocs.get(activite.bloc_id) if activite else None
        if mots and not all(m in _texte_recherche(seance, activite, bloc) for m in mots):
            continue
        passage = ""
        if mots:
            for fichier in seance.fichiers:
                if any(m in fichier.texte_normalise for m in mots):
                    passage = extrait(fichier.texte_extrait, mots)
                    break
        resultats.append(Resultat(seance, passage))

    def cle_activite(activite: Activite | None):
        if activite is None:
            return (1, 0, 0, "")
        bloc = blocs.get(activite.bloc_id)
        return (0, bloc.referentiel_id if bloc else 0, (bloc.ordre if bloc else 0) * 1000 + activite.ordre, activite.code)

    par_activite: dict[int | None, GroupeActivite] = {}
    for resultat in sorted(
        resultats,
        key=lambda r: (
            cle_activite(activites.get(r.seance.activite_id)),
            r.seance.dossier is None,
            libelle_dossier(r.seance.dossier),
            r.seance.numero,
        ),
    ):
        groupe = par_activite.setdefault(
            resultat.seance.activite_id, GroupeActivite(activites.get(resultat.seance.activite_id))
        )
        if not groupe.dossiers or groupe.dossiers[-1].dossier is not resultat.seance.dossier:
            groupe.dossiers.append(GroupeDossier(resultat.seance.dossier))
        groupe.dossiers[-1].resultats.append(resultat)
    return list(par_activite.values())


def seances_par_activite(session: Session) -> dict[int, int]:
    compte: dict[int, int] = {}
    for seance in session.exec(select(Seance).where(Seance.activite_id.is_not(None))):
        compte[seance.activite_id] = compte.get(seance.activite_id, 0) + 1
    return compte


def duree_par_activite(session: Session) -> dict[int, int]:
    """Durée totale (minutes) des séances préparées pour chaque activité."""
    durees: dict[int, int] = {}
    for seance in session.exec(select(Seance).where(Seance.activite_id.is_not(None))):
        durees[seance.activite_id] = durees.get(seance.activite_id, 0) + seance.duree_min
    return durees


# --- Statut des séances par groupe --------------------------------------------------


@dataclass(frozen=True)
class Cible:
    classe: Classe
    groupe: Groupe | None
    libelle: str

    @property
    def cle(self) -> tuple[int, int | None]:
        return (self.classe.id, self.groupe.id if self.groupe else None)


def cibles(session: Session, annee: AnneeScolaire | None, seance: Seance) -> list[Cible]:
    """Les groupes de l'année concernés par la séance (classes qui suivent son référentiel)."""
    if annee is None:
        return []
    classes = classes_de_l_annee(session, annee)
    if seance.activite_id:
        activite = session.get(Activite, seance.activite_id)
        bloc = session.get(Bloc, activite.bloc_id) if activite else None
        if bloc:
            classes = [c for c in classes if c.referentiel_id == bloc.referentiel_id] or classes
    plusieurs = len(classes) > 1
    resultat = []
    for classe in classes:
        for groupe in classe.groupes or [None]:
            nom = groupe.nom if groupe else "Classe entière"
            resultat.append(Cible(classe, groupe, f"{classe.nom} · {nom}" if plusieurs else nom))
    return resultat


def statuts(session: Session, seance: Seance) -> dict[tuple[int, int | None], str]:
    lignes = session.exec(select(StatutSeance).where(StatutSeance.seance_id == seance.id))
    return {(l.classe_id, l.groupe_id): l.statut for l in lignes}


def definir_statut(session: Session, seance: Seance, classe_id: int, groupe_id: int | None, statut: str) -> None:
    if statut not in LIBELLES_STATUT:
        raise ValueError(statut)
    condition_groupe = StatutSeance.groupe_id == groupe_id if groupe_id is not None else StatutSeance.groupe_id.is_(None)
    ligne = session.exec(
        select(StatutSeance).where(StatutSeance.seance_id == seance.id, StatutSeance.classe_id == classe_id, condition_groupe)
    ).first() or StatutSeance(seance_id=seance.id, classe_id=classe_id, groupe_id=groupe_id)
    ligne.statut = statut
    session.add(ligne)
    session.commit()


def faire_avancer(session: Session, seance: Seance, classe_id: int, groupe_id: int | None) -> str:
    actuel = statuts(session, seance).get((classe_id, groupe_id), A_FAIRE)
    suivant = STATUT_SUIVANT[actuel]
    definir_statut(session, seance, classe_id, groupe_id, suivant)
    return suivant
