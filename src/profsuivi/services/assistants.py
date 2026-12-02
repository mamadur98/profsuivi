"""Fonctions IA du lot 9 : analyse du texte du titulaire, photo d'emploi du temps,
rattachement d'un cours au référentiel, séance « dans mon style ».

Rien n'est appliqué sans validation : chaque fonction renvoie une proposition, que
l'écran montre avant de l'enregistrer (cahier des charges, §4.5 et §7).
"""

import io
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from sqlmodel import Session, select

from ..config import Emplacements
from ..modeles import Activite, Bloc, Classe, Competence, Etablissement, Referentiel, Seance
from . import bibliotheque as biblio
from . import calendrier as cal
from . import ia, markdown, methodologie, suivi
from .erreurs import ErreurSaisie
from .generateur import extrait_referentiel, texte_des_cours, texte_methodologie

TEXTE_MAX = 60_000


def _sans_accents(texte: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texte or "") if not unicodedata.combining(c)).casefold().strip()


def liste_referentiel(session: Session, referentiel: Referentiel) -> str:
    """Les activités et compétences du référentiel, telles qu'on les donne à l'IA."""
    return extrait_referentiel(session, suivi.activites(referentiel))


def texte_du_fichier(emplacements: Emplacements, nom: str, contenu: bytes) -> str:
    """Le texte d'un document joint (Word, PDF, PowerPoint, texte)."""
    type_ = biblio.TYPES.get(Path(nom or "").suffix.lower())
    if type_ not in biblio.TYPES_LISIBLES:
        raise ErreurSaisie("Joins un document Word, PDF, PowerPoint ou texte, ou une photo JPEG ou PNG (sur iPhone, une capture d'écran convient).")
    chemin = emplacements.temporaire / f"lecture-{abs(hash((nom, len(contenu))))}{Path(nom).suffix.lower()}"
    try:
        chemin.write_bytes(contenu)
        texte, lu = biblio.extraire_texte(chemin, type_)
    finally:
        chemin.unlink(missing_ok=True)
    if not lu or not texte.strip():
        raise ErreurSaisie("Le texte de ce document n'a pas pu être lu. Copie-colle son contenu à la place.")
    return texte


# --- Ce que le titulaire a déjà fait ------------------------------------------------

SCHEMA_TITULAIRE = {
    "type": "object",
    "properties": {
        "activites": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "code": {"type": "string"},
                    "statut": {"type": "string", "enum": ["fait", "en_cours"]},
                    "evaluee": {"type": "boolean"},
                    "extrait": {"type": "string"},
                },
                "required": ["code", "statut", "evaluee", "extrait"],
                "additionalProperties": False,
            },
        },
        "remarque": {"type": "string"},
    },
    "required": ["activites", "remarque"],
    "additionalProperties": False,
}


@dataclass
class LigneAnalyse:
    activite: Activite
    statut: str  # statut du suivi proposé : fait_titulaire ou en_cours
    evaluee: bool
    extrait: str
    actuel: suivi.Etat

    @property
    def change(self) -> bool:
        return self.actuel.statut != self.statut or (self.evaluee and not self.actuel.evaluee)


@dataclass
class Analyse:
    lignes: list[LigneAnalyse] = field(default_factory=list)
    remarque: str = ""
    inconnus: list[str] = field(default_factory=list)  # codes renvoyés qui ne sont pas dans le référentiel


def analyser_titulaire(
    session: Session, emplacements: Emplacements, classe: Classe, vue: int | str, texte: str, image: dict | None = None
) -> Analyse:
    referentiel = session.get(Referentiel, classe.referentiel_id) if classe.referentiel_id else None
    if referentiel is None:
        raise ErreurSaisie("Choisis d'abord le référentiel de la classe.")
    texte = (texte or "").strip()
    if not texte and image is None:
        raise ErreurSaisie("Écris ou colle d'abord ce que le titulaire a fait (ou joins un fichier ou une photo).")
    consigne = f"# Référentiel\n{liste_referentiel(session, referentiel)}\n\n# Ce que le titulaire a fait\n{texte[:TEXTE_MAX] or '(voir la photo jointe)'}"
    contenu: str | list = [image, {"type": "text", "text": consigne}] if image else consigne
    donnees = ia.appeler(emplacements, "analyser_titulaire", contenu, SCHEMA_TITULAIRE, effort="medium", max_tokens=16000).donnees
    par_code = {a.code.strip().casefold(): a for a in suivi.activites(referentiel)}
    analyse = Analyse(remarque=donnees.get("remarque", ""))
    vues = set()
    for proposition in donnees["activites"]:
        activite = par_code.get(str(proposition["code"]).strip().casefold())
        if activite is None:
            analyse.inconnus.append(str(proposition["code"]))
            continue
        if activite.id in vues:
            continue
        vues.add(activite.id)
        statut = suivi.FAIT_TITULAIRE if proposition["statut"] == "fait" else suivi.EN_COURS
        actuel = suivi.etats(session, classe, vue, [activite])[activite.id]
        analyse.lignes.append(LigneAnalyse(activite, statut, bool(proposition["evaluee"]), str(proposition["extrait"])[:400], actuel))
    analyse.lignes.sort(key=lambda l: (session.get(Bloc, l.activite.bloc_id).ordre, l.activite.ordre))
    return analyse


def appliquer_analyse(session: Session, classe: Classe, vue: int | str, choix: list[tuple[int, str, bool]]) -> int:
    """Applique les lignes validées : (activité, statut, évaluée). Renvoie le nombre de lignes appliquées."""
    referentiel = session.get(Referentiel, classe.referentiel_id) if classe.referentiel_id else None
    activites = {a.id: a for a in suivi.activites(referentiel)} if referentiel else {}
    nombre = 0
    for activite_id, statut, evaluee in choix:
        activite = activites.get(activite_id)
        if activite is None or statut not in suivi.STATUTS:
            continue
        suivi.definir(session, classe, activite, vue, statut=statut, evaluee=True if evaluee else None, source="analyse_ia")
        nombre += 1
    return nombre


# --- Photo de l'emploi du temps -----------------------------------------------------

JOURS = {"lundi": 0, "mardi": 1, "mercredi": 2, "jeudi": 3, "vendredi": 4}
SCHEMA_EDT = {
    "type": "object",
    "properties": {
        "creneaux": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "jour": {"type": "string", "enum": list(JOURS)},
                    "debut": {"type": "string"},
                    "fin": {"type": "string"},
                    "intitule": {"type": "string"},
                    "classe": {"type": "string"},
                    "groupe": {"type": "string"},
                    "salle": {"type": "string"},
                    "semaine": {"type": "string", "enum": ["A", "B", "AB"]},
                },
                "required": ["jour", "debut", "fin", "intitule", "classe", "groupe", "salle", "semaine"],
                "additionalProperties": False,
            },
        },
        "remarque": {"type": "string"},
    },
    "required": ["creneaux", "remarque"],
    "additionalProperties": False,
}


@dataclass
class CreneauLu:
    jour: int
    debut: str
    fin: str
    intitule: str
    classe_lue: str
    groupe_lu: str
    salle: str
    semaine: str
    pour: str  # « c:<classe> » ou « g:<groupe> » si la classe lue est l'une des miennes, sinon vide

    @property
    def reconnu(self) -> bool:
        return bool(self.pour)


def _compact(texte: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _sans_accents(texte))


def rapprocher(etablissement: Etablissement, classe_lue: str, groupe_lu: str) -> str:
    """Retrouve la classe (et le groupe) parmi les miennes, d'après les textes lus sur la photo."""
    classe_lue, groupe_lu = _compact(classe_lue), _compact(groupe_lu)
    for classe in etablissement.classes:
        nom = _compact(classe.nom)
        if not nom or not classe_lue or (nom not in classe_lue and classe_lue not in nom):
            continue
        for groupe in classe.groupes:
            nom_groupe = _compact(groupe.nom)
            if groupe_lu and nom_groupe and (groupe_lu == nom_groupe or groupe_lu.endswith(nom_groupe) or nom_groupe.endswith(groupe_lu)):
                return f"g:{groupe.id}"
        return f"c:{classe.id}"
    return ""


def lire_photo_edt(emplacements: Emplacements, etablissement: Etablissement, image: dict) -> tuple[list[CreneauLu], str]:
    consigne = "Voici la photo de mon emploi du temps. Extrais tous les créneaux visibles."
    donnees = ia.appeler(emplacements, "lire_emploi_du_temps", [image, {"type": "text", "text": consigne}], SCHEMA_EDT, effort="medium", max_tokens=16000).donnees
    lus = []
    for brut in donnees["creneaux"]:
        lus.append(CreneauLu(
            jour=JOURS.get(brut["jour"], 0), debut=brut["debut"], fin=brut["fin"], intitule=brut["intitule"][:120],
            classe_lue=brut["classe"][:60], groupe_lu=brut["groupe"][:40], salle=brut["salle"][:40],
            semaine=brut["semaine"] if brut["semaine"] in cal.SEMAINES else "AB",
            pour=rapprocher(etablissement, brut["classe"], brut["groupe"]),
        ))  # fmt: skip
    lus.sort(key=lambda c: (c.jour, c.debut.zfill(5)))
    return lus, donnees.get("remarque", "")


# --- Rattachement d'un cours au référentiel -----------------------------------------

SCHEMA_RATTACHEMENT = {
    "type": "object",
    "properties": {
        "activite": {"type": "string"},
        "competences": {"type": "array", "items": {"type": "string"}},
        "justification": {"type": "string"},
    },
    "required": ["activite", "competences", "justification"],
    "additionalProperties": False,
}


@dataclass
class Rattachement:
    activite: Activite | None
    competences: set[int]
    justification: str


def proposer_rattachement(session: Session, emplacements: Emplacements, seance: Seance, referentiel: Referentiel) -> Rattachement:
    cours, _ = texte_des_cours([seance])
    if not cours.strip():
        raise ErreurSaisie("Le texte de cette séance n'a pas pu être lu : l'IA ne peut rien proposer. Choisis l'activité à la main.")
    contenu = (
        f"# Référentiel\n{liste_referentiel(session, referentiel)}\n\n"
        f"# Cours : {seance.titre or 'Séance ' + str(seance.numero)}\n{cours[:TEXTE_MAX]}"
    )
    donnees = ia.appeler(emplacements, "rattacher_competences", contenu, SCHEMA_RATTACHEMENT, effort="low", max_tokens=8000).donnees
    activites = {a.code.strip().casefold(): a for a in suivi.activites(referentiel)}
    activite = activites.get(donnees["activite"].strip().casefold())
    competences: set[int] = set()
    if activite is not None:
        codes = {c.strip().casefold() for c in donnees["competences"]}
        competences = {c.id for c in session.exec(select(Competence).where(Competence.activite_id == activite.id)) if c.code.strip().casefold() in codes}
    return Rattachement(activite, competences, donnees["justification"][:600])


def referentiel_pour(session: Session, seance: Seance) -> Referentiel | None:
    """Le référentiel de l'activité de la séance, sinon le premier installé."""
    if seance.activite_id and (activite := session.get(Activite, seance.activite_id)):
        bloc = session.get(Bloc, activite.bloc_id)
        if bloc:
            return session.get(Referentiel, bloc.referentiel_id)
    return session.exec(select(Referentiel)).first()


# --- Séance dans mon style ----------------------------------------------------------

SCHEMA_STYLE = {
    "type": "object",
    "properties": {
        "titre": {"type": "string"},
        "duree_min": {"type": "integer"},
        "fiche_prof": {"type": "string"},
        "fiche_eleve": {"type": "string"},
    },
    "required": ["titre", "duree_min", "fiche_prof", "fiche_eleve"],
    "additionalProperties": False,
}


def _docx(titre: str, texte: str) -> io.BytesIO:
    import docx

    document = docx.Document()
    document.add_heading(titre, level=0)
    markdown.vers_docx(document, texte)
    flux = io.BytesIO()
    document.save(flux)
    flux.seek(0)
    return flux


def seance_dans_mon_style(
    session: Session, emplacements: Emplacements, activite: Activite, remplacee: Seance | None = None, consignes: str = ""
) -> Seance:
    """Prépare une séance (fiche prof + fiche élève, en Word) en imitant les séances modèles.

    Nouvelle séance : rangée avec l'activité. Remplacement : les deux fiches sont ajoutées à la
    séance choisie, ses anciens fichiers sont gardés.
    """
    methodo = methodologie.lire(session)
    modeles = [s for s in (session.get(Seance, i) for i in methodo["modeles"]) if s is not None]
    texte_modeles, _ = texte_des_cours(modeles)
    morceaux = [
        f"# Activité\n{extrait_referentiel(session, [activite])}",
        f"# Ma méthodologie\n{texte_methodologie(session) or 'Non précisée.'}",
        "# Mes séances modèles (imite leur style)\n" + (texte_modeles[:TEXTE_MAX] or "Aucune séance modèle choisie : suis la méthodologie."),
    ]
    if remplacee is not None:
        texte_remplacee, _ = texte_des_cours([remplacee])
        morceaux.append(f"# Séance à remplacer : {remplacee.titre}\n{texte_remplacee[:TEXTE_MAX] or '(texte non disponible)'}")
    if consignes.strip():
        morceaux.append(f"# Mes consignes\n{consignes.strip()[:4000]}")
    donnees = ia.appeler(emplacements, "seance_dans_mon_style", "\n\n".join(morceaux), SCHEMA_STYLE, effort="medium").donnees

    titre = " ".join(donnees["titre"].split())[:120] or f"Séance · {activite.intitule}"
    if remplacee is None:
        seance = Seance(activite_id=activite.id, numero=biblio._prochain_numero(session, None, activite.id), titre=titre,
                        duree_min=max(15, min(600, int(donnees["duree_min"] or 120))), notes="Préparée par l'IA dans ton style : relis-la avant de l'utiliser.")  # fmt: skip
        session.add(seance)
        session.commit()
        session.refresh(seance)
        suffixe = ""
    else:
        seance = remplacee
        suffixe = " (nouvelle version)"
    biblio.ajouter_fichier(session, emplacements, seance, f"Fiche prof · {titre}{suffixe}.docx", _docx(f"Fiche prof · {titre}", donnees["fiche_prof"]))
    biblio.ajouter_fichier(session, emplacements, seance, f"Fiche élève · {titre}{suffixe}.docx", _docx(titre, donnees["fiche_eleve"]))
    session.commit()
    session.refresh(seance)
    return seance


# --- Référentiel depuis son PDF officiel --------------------------------------------

_COMPETENCE = {"type": "object", "properties": {k: {"type": "string"} for k in ("code", "intitule", "indicateurs")},
               "required": ["code", "intitule", "indicateurs"], "additionalProperties": False}  # fmt: skip
_ACTIVITE = {"type": "object", "properties": {"code": {"type": "string"}, "intitule": {"type": "string"}, "competences": {"type": "array", "items": _COMPETENCE}},
             "required": ["code", "intitule", "competences"], "additionalProperties": False}  # fmt: skip
_BLOC = {"type": "object", "properties": {"code": {"type": "string"}, "intitule": {"type": "string"}, "activites": {"type": "array", "items": _ACTIVITE}},
         "required": ["code", "intitule", "activites"], "additionalProperties": False}  # fmt: skip
SCHEMA_REFERENTIEL = {
    "type": "object",
    "properties": {**{k: {"type": "string"} for k in ("identifiant", "nom", "intitule", "niveau")}, "blocs": {"type": "array", "items": _BLOC}},
    "required": ["identifiant", "nom", "intitule", "niveau", "blocs"],
    "additionalProperties": False,
}
TEXTE_REFERENTIEL_MAX = 400_000


def decouper_referentiel(emplacements: Emplacements, nom: str, contenu: bytes) -> tuple[dict, bool]:
    """Le référentiel proposé par l'IA (au format de referentiels/FORMAT.md), à relire avant de l'installer.

    Renvoie aussi vrai si le texte du PDF a dû être raccourci.
    """
    if Path(nom or "").suffix.lower() != ".pdf":
        raise ErreurSaisie("Choisis le PDF du référentiel officiel.")
    texte = texte_du_fichier(emplacements, nom, contenu)
    raccourci = len(texte) > TEXTE_REFERENTIEL_MAX
    donnees = ia.appeler(emplacements, "decouper_referentiel", texte[:TEXTE_REFERENTIEL_MAX], SCHEMA_REFERENTIEL, effort="medium").donnees
    for bloc in donnees["blocs"]:
        for activite in bloc["activites"]:
            for competence in activite["competences"]:
                if not competence.get("indicateurs"):
                    competence.pop("indicateurs", None)
    return {"format": "profsuivi-referentiel", "version_format": 1, **donnees, "source": f"Découpé par l'IA depuis {nom}, relu par l'enseignant"}, raccourci
