"""Générateur de documents (cahier des charges, §4.6) : exercices, fiches, contrôles, sujets type examen.

Ce qui est envoyé à l'IA : la demande et les réglages, l'extrait du référentiel (activités et
compétences de la source choisie), le texte des cours concernés, la méthodologie et l'entreprise.
Chaque document est enregistré, rattaché à l'activité et à l'entreprise, et exportable en Word et PDF.
"""

import json
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from sqlmodel import Session, select

from .. import format_fr
from ..config import Emplacements
from ..modeles import Activite, Bloc, Competence, DocumentGenere, Dossier, Entreprise, Referentiel, Seance
from . import entreprises as banque
from . import ia, markdown, methodologie
from .annee import lire_profil
from .erreurs import ErreurSaisie
from .pdf import DocumentPDF, nom_de_fichier

TYPES = {"exercice": "Exercice", "fiche": "Fiche d'activité", "controle": "Contrôle", "examen": "Sujet type examen"}
FORMATS = {
    "situation": "Mise en situation professionnelle (type épreuve)",
    "qcm": "QCM",
    "questions": "Questions de cours",
    "mixte": "Mixte",
}
DUREES = {30: "30 min", 60: "1 h", 90: "1 h 30", 120: "2 h", 180: "3 h"}
BAREMES = {"20": "Noté sur 20 points", "10": "Noté sur 10 points", "competences": "Par compétences (A / EC / NA)"}
MODES_ENTREPRISE = {"reelle": "Entreprise réelle", "fictive": "Entreprise fictive", "aucune": "Sans entreprise"}
TEXTE_COURS_MAX = 150_000  # caractères de cours envoyés au plus (coût et durée de la génération)
SOUS_DOSSIER = "generes"

SCHEMA_DOCUMENT = {
    "type": "object",
    "properties": {
        "titre": {"type": "string"},
        "sujet": {"type": "string"},
        "sujet_b": {"type": "string"},
        "version_adaptee": {"type": "string"},
        "corrige": {"type": "string"},
        "entreprise": {
            "type": "object",
            "properties": {k: {"type": "string"} for k in ("nom", "secteur", "activite", "themes", "donnees_fictives")},
            "required": ["nom", "secteur", "activite", "themes", "donnees_fictives"],
            "additionalProperties": False,
        },
    },
    "required": ["titre", "sujet", "sujet_b", "version_adaptee", "corrige", "entreprise"],
    "additionalProperties": False,
}


@dataclass
class Demande:
    texte: str = ""
    type: str = "controle"
    source: str = ""  # « a:<activité> », « d:<dossier> », « b:<bloc> », « s:<séance> »
    format: str = "situation"
    duree_min: int = 60
    bareme: str = "20"
    mode_entreprise: str = "reelle"
    entreprise_id: int | None = None
    entreprise_nom: str = ""
    corrige: bool = True
    deux_sujets: bool = False
    adaptee: bool = False

    def verifier(self) -> "Demande":
        if not self.texte.strip() and not self.source:
            raise ErreurSaisie("Écris ta demande, ou choisis au moins une source (activité, dossier, bloc).", "texte")
        self.texte = self.texte.strip()[:4000]
        self.type = self.type if self.type in TYPES else "exercice"
        self.format = self.format if self.format in FORMATS else "mixte"
        self.duree_min = self.duree_min if self.duree_min in DUREES else 60
        self.bareme = self.bareme if self.bareme in BAREMES else "20"
        self.mode_entreprise = self.mode_entreprise if self.mode_entreprise in MODES_ENTREPRISE else "aucune"
        self.entreprise_nom = " ".join(self.entreprise_nom.split())[:120]
        return self


# --- Sources ------------------------------------------------------------------------


@dataclass
class Source:
    libelle: str = ""
    activites: list[Activite] | None = None
    seances: list[Seance] | None = None
    seance: Seance | None = None


def options_sources(session: Session, choisie: str = "") -> list[tuple[str, list[tuple[str, str]]]]:
    """Groupes d'options : blocs, activités, dossiers (et la séance choisie, pour une variante)."""
    groupes = []
    if choisie.startswith("s:") and (source := lire_source(session, choisie)).seance is not None:
        groupes.append(("Séance de la bibliothèque", [(choisie, source.libelle)]))
    for referentiel in session.exec(select(Referentiel)):
        blocs = list(referentiel.blocs)
        groupes.append((f"{referentiel.nom} · blocs", [(f"b:{b.id}", f"Bloc {b.code} entier · {b.intitule}") for b in blocs]))
        groupes.append((f"{referentiel.nom} · activités", [(f"a:{a.id}", f"Activité {a.code} · {a.intitule}") for b in blocs for a in b.activites]))
    dossiers = list(session.exec(select(Dossier)))
    if dossiers:
        groupes.append(("Dossiers de la bibliothèque", [(f"d:{d.id}", " · ".join(x for x in (f"Dossier {d.numero}" if d.numero else "Dossier", d.intitule) if x)) for d in dossiers]))
    return groupes


def lire_source(session: Session, code: str) -> Source:
    genre, _, identifiant = (code or "").partition(":")
    if not identifiant.isdigit():
        return Source()
    numero = int(identifiant)
    if genre == "a" and (activite := session.get(Activite, numero)):
        seances = list(session.exec(select(Seance).where(Seance.activite_id == activite.id)))
        return Source(f"Activité {activite.code} · {activite.intitule}", [activite], seances)
    if genre == "b" and (bloc := session.get(Bloc, numero)):
        activites = list(bloc.activites)
        ids = [a.id for a in activites]
        seances = list(session.exec(select(Seance).where(Seance.activite_id.in_(ids)))) if ids else []
        return Source(f"Bloc {bloc.code} · {bloc.intitule}", activites, seances)
    if genre == "d" and (dossier := session.get(Dossier, numero)):
        activite = session.get(Activite, dossier.activite_id) if dossier.activite_id else None
        return Source(" · ".join(x for x in (f"Dossier {dossier.numero}", dossier.intitule) if x), [activite] if activite else [], list(dossier.seances))
    if genre == "s" and (seance := session.get(Seance, numero)):
        activite = session.get(Activite, seance.activite_id) if seance.activite_id else None
        return Source(f"Séance {seance.numero} · {seance.titre}", [activite] if activite else [], [seance], seance)
    return Source()


def extrait_referentiel(session: Session, activites: list[Activite]) -> str:
    lignes = []
    referentiels_vus = set()
    for activite in activites:
        bloc = session.get(Bloc, activite.bloc_id)
        referentiel = session.get(Referentiel, bloc.referentiel_id) if bloc else None
        if referentiel and referentiel.id not in referentiels_vus:
            referentiels_vus.add(referentiel.id)
            lignes.append(f"Diplôme : {referentiel.nom} · {referentiel.intitule} {referentiel.niveau}".strip())
        if bloc:
            lignes.append(f"\nBloc {bloc.code} : {bloc.intitule}")
        lignes.append(f"Activité {activite.code} : {activite.intitule}")
        for competence in session.exec(select(Competence).where(Competence.activite_id == activite.id).order_by(Competence.ordre)):
            lignes.append(f"- Compétence {competence.code} : {competence.intitule}" + (f" (indicateurs : {competence.indicateurs})" if competence.indicateurs else ""))
    return "\n".join(lignes)


def texte_des_cours(seances: list[Seance]) -> tuple[str, bool]:
    """Le texte extrait des fichiers des séances, et s'il a fallu le raccourcir."""
    morceaux, total, raccourci = [], 0, False
    for seance in sorted(seances, key=lambda s: (s.dossier_id or 0, s.numero)):
        for fichier in seance.fichiers:
            if not fichier.texte_extrait:
                continue
            entete = f"\n--- {seance.titre or 'Séance ' + str(seance.numero)} · {fichier.nom} ---\n"
            reste = TEXTE_COURS_MAX - total
            if reste <= 0:
                raccourci = True
                break
            texte = fichier.texte_extrait
            if len(texte) > reste:
                texte, raccourci = texte[:reste], True
            morceaux.append(entete + texte)
            total += len(texte)
    return "".join(morceaux).strip(), raccourci


def texte_methodologie(session: Session) -> str:
    methodo = methodologie.lire(session)
    lignes = []
    if methodo["etapes"]:
        lignes.append("Déroulé type : " + " ; ".join(f"{e.get('titre', '')} ({e.get('duree', '')} min)" for e in methodo["etapes"]))
    if methodo["habitudes"]:
        lignes.append(f"Habitudes : {methodo['habitudes']}")
    if methodo["supports"]:
        lignes.append("Supports produits : " + ", ".join(methodo["supports"]))
    return "\n".join(lignes)


# --- Génération ---------------------------------------------------------------------


def _entreprise_choisie(session: Session, demande: Demande) -> Entreprise | None:
    if demande.mode_entreprise == "aucune":
        return None
    if demande.entreprise_id:
        entreprise = session.get(Entreprise, demande.entreprise_id)
        if entreprise is not None and entreprise.reelle == (demande.mode_entreprise == "reelle"):
            return entreprise
    if demande.entreprise_nom:
        return banque.par_nom(session, demande.entreprise_nom)
    return None


def construire_message(session: Session, demande: Demande, source: Source, entreprise: Entreprise | None) -> tuple[str, bool]:
    cours, raccourci = texte_des_cours(source.seances or [])
    options = [
        "corrigé détaillé et barème" if demande.corrige else "pas de corrigé",
        "deux sujets A et B" if demande.deux_sujets else "un seul sujet",
        "avec une version adaptée (DYS, tiers-temps)" if demande.adaptee else "pas de version adaptée",
    ]
    if demande.mode_entreprise == "aucune":
        contexte = "Sans entreprise."
    elif entreprise is not None:
        contexte = banque.description(entreprise)
    elif demande.mode_entreprise == "reelle":
        contexte = f"Entreprise réelle : {demande.entreprise_nom}" if demande.entreprise_nom else "Entreprise réelle : choisis une entreprise réelle connue et adaptée au sujet."
    else:
        contexte = f"Entreprise fictive : invente-la{' (nom souhaité : ' + demande.entreprise_nom + ')' if demande.entreprise_nom else ''}."
    profil = lire_profil(session)
    parties = [
        f"# Demande du professeur\n{demande.texte or '(pas de précision : suis les réglages)'}",
        "# Réglages\n" + "\n".join([
            f"Type de document : {TYPES[demande.type]}",
            f"Format : {FORMATS[demande.format]}",
            f"Durée : {DUREES[demande.duree_min]}",
            f"Barème : {BAREMES[demande.bareme]}",
            f"Options : {', '.join(options)}",
            f"Matière du professeur : {profil['matiere']}" if profil["matiere"] else "",
        ]).strip(),  # fmt: skip
        f"# Source choisie\n{source.libelle or 'Aucune source précise'}",
        f"# Référentiel\n{extrait_referentiel(session, source.activites or []) or 'Non précisé.'}",
        f"# Entreprise\n{contexte}",
        f"# Méthodologie du professeur\n{texte_methodologie(session) or 'Non précisée.'}",
        "# Texte des cours\n" + (cours or "Aucun cours importé pour cette source : appuie-toi sur le référentiel.")
        + ("\n(Les cours étaient trop longs : seul le début a été transmis.)" if raccourci else ""),
    ]
    return "\n\n".join(parties), raccourci


def _avec_mention(texte: str) -> str:
    if not texte or banque.MENTION.rstrip(".").casefold() in texte.casefold():
        return texte
    return texte.rstrip() + f"\n\n*{banque.MENTION}*"


def generer(session: Session, emplacements: Emplacements, demande: Demande) -> DocumentGenere:
    demande.verifier()
    source = lire_source(session, demande.source)
    entreprise = _entreprise_choisie(session, demande)
    message, _ = construire_message(session, demande, source, entreprise)
    donnees = ia.appeler(emplacements, "generer_document", message, SCHEMA_DOCUMENT, effort="medium").donnees

    infos = donnees.get("entreprise") or {}
    if demande.mode_entreprise != "aucune" and entreprise is None and (infos.get("nom") or demande.entreprise_nom):
        nom = demande.entreprise_nom or infos["nom"]
        entreprise = banque.par_nom(session, nom) or banque.creer(
            session, nom, demande.mode_entreprise == "reelle", secteur=infos.get("secteur", ""), activite=infos.get("activite", ""),
            themes=infos.get("themes", ""), donnees_fictives="" if demande.mode_entreprise == "reelle" else infos.get("donnees_fictives", ""),
        )  # fmt: skip
    elif entreprise is not None and not entreprise.reelle and not entreprise.donnees_fictives and infos.get("donnees_fictives"):
        entreprise.donnees_fictives = infos["donnees_fictives"][:5000]  # les chiffres inventés restent les mêmes ensuite
        session.add(entreprise)

    reelle = entreprise is not None and entreprise.reelle
    sujet, sujet_b, adapte = donnees["sujet"], donnees["sujet_b"], donnees["version_adaptee"]
    if reelle:
        sujet, sujet_b, adapte = _avec_mention(sujet), _avec_mention(sujet_b), _avec_mention(adapte)
    parametres = {k: v for k, v in asdict(demande).items() if k != "texte"}
    document = DocumentGenere(
        type=demande.type, titre=(donnees["titre"] or TYPES[demande.type])[:200], demande=demande.texte,
        activite_id=source.activites[0].id if source.activites else None, seance_id=source.seance.id if source.seance else None,
        entreprise_id=entreprise.id if entreprise else None, parametres_json=json.dumps(parametres, ensure_ascii=False),
        contenu=sujet, contenu_b=sujet_b if demande.deux_sujets else "", adapte=adapte if demande.adaptee else "",
        corrige=donnees["corrige"] if demande.corrige else "",
    )  # fmt: skip
    session.add(document)
    session.commit()
    session.refresh(document)
    return document


def lister(session: Session, nombre: int | None = None) -> list[DocumentGenere]:
    requete = select(DocumentGenere).order_by(DocumentGenere.cree_le.desc(), DocumentGenere.id.desc())
    if nombre:
        requete = requete.limit(nombre)
    return list(session.exec(requete))


def parametres(document: DocumentGenere) -> dict:
    try:
        return json.loads(document.parametres_json or "{}")
    except json.JSONDecodeError:
        return {}


def resume(document: DocumentGenere) -> str:
    """« Contrôle · 1 h · sur 20 »"""
    reglages = parametres(document)
    morceaux = [TYPES.get(document.type, "Document")]
    if reglages.get("duree_min") in DUREES:
        morceaux.append(DUREES[reglages["duree_min"]])
    if reglages.get("bareme") in BAREMES:
        morceaux.append({"20": "sur 20", "10": "sur 10", "competences": "par compétences"}[reglages["bareme"]])
    return " · ".join(morceaux)


# --- Exports Word et PDF ------------------------------------------------------------

PARTIES = {"sujet": "Sujet", "corrige": "Corrigé"}


def _sections(document: DocumentGenere, partie: str) -> list[tuple[str, str]]:
    """(titre de la partie, Markdown) à mettre dans le fichier."""
    if partie == "corrige":
        return [("Corrigé et barème", document.corrige)] if document.corrige else []
    sections = [("Sujet A" if document.contenu_b else "", document.contenu)]
    if document.contenu_b:
        sections.append(("Sujet B", document.contenu_b))
    if document.adapte:
        sections.append(("Version adaptée", document.adapte))
    return sections


def _dossier(emplacements: Emplacements) -> Path:
    dossier = emplacements.fichiers / SOUS_DOSSIER
    dossier.mkdir(parents=True, exist_ok=True)
    return dossier


def _entete(session: Session) -> str:
    profil = lire_profil(session)
    return profil["matiere"]


def exporter(session: Session, emplacements: Emplacements, document: DocumentGenere, partie: str, format_: str) -> Path:
    """Écrit le fichier Word ou PDF du sujet (ou du corrigé) dans fichiers/generes/ et renvoie son chemin."""
    if partie not in PARTIES or format_ not in ("docx", "pdf"):
        raise ErreurSaisie("Export inconnu.")
    sections = _sections(document, partie)
    if not sections:
        raise ErreurSaisie("Ce document n'a pas de corrigé.")
    titre = document.titre + (" · Corrigé" if partie == "corrige" else "")
    nom = nom_de_fichier(f"{document.id:03d}", document.titre, PARTIES[partie], extension=format_)
    chemin = _dossier(emplacements) / nom
    entreprise = session.get(Entreprise, document.entreprise_id) if document.entreprise_id else None
    mention = banque.MENTION if entreprise is not None and entreprise.reelle else ""
    matiere = _entete(session)

    if format_ == "docx":
        import docx
        from docx.enum.text import WD_BREAK

        fichier = docx.Document()
        entete = fichier.add_paragraph()
        entete.add_run(" · ".join(x for x in (matiere, resume(document)) if x)).italic = True
        if partie == "sujet":
            fichier.add_paragraph("Nom : ………………………………   Prénom : ………………………………   Classe : ………………")
        fichier.add_heading(titre, level=0)
        for rang, (intitule, texte) in enumerate(sections):
            if rang:
                fichier.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
            if intitule:
                fichier.add_heading(intitule, level=1)
            markdown.vers_docx(fichier, texte)
        if mention and mention.rstrip(".") not in "".join(t for _, t in sections):
            fichier.add_paragraph().add_run(mention).italic = True
        fichier.save(str(chemin))
    else:
        pdf = DocumentPDF(titre, entete=titre, edite_le=date.today())
        for rang, (intitule, texte) in enumerate(sections):
            pdf.add_page()
            if rang == 0:
                pdf.mention(" · ".join(x for x in (matiere, resume(document)) if x))
                if partie == "sujet":
                    pdf.paragraphe("Nom : ………………………   Prénom : ………………………   Classe : ……………", taille=10)
                pdf.titre(titre)
            if intitule:
                pdf.section(intitule, partie=True)
            markdown.vers_pdf(pdf, texte)
        if mention and mention.rstrip(".") not in "".join(t for _, t in sections):
            pdf.mention(mention)
        pdf.output(str(chemin))
    return chemin


def compter_controles(session: Session) -> int:
    """Contrôles et sujets type examen générés (chiffre clé du tableau de bord)."""
    return len(session.exec(select(DocumentGenere.id).where(DocumentGenere.type.in_(("controle", "examen")))).all())


def date_courte(document: DocumentGenere) -> str:
    moment = document.cree_le
    return f"{moment.day} {format_fr.MOIS_COURTS[moment.month - 1]}"
