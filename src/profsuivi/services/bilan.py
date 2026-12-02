"""Exports PDF (cahier des charges, §4.12) : chaque écran tel qu'il est affiché, et le bilan combiné.

Le bilan réunit, dans un seul fichier : une page de garde, un sommaire, puis les parties choisies
(tableau de bord, suivi du référentiel, cahier de textes, calendrier), sur une période et pour
la classe entière ou un groupe, selon trois modèles : bilan complet, passation au titulaire,
version pour la direction ou l'inspection. Tout est rangé dans fichiers/exports/.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from sqlmodel import Session, select

from .. import format_fr
from ..config import Emplacements
from ..modeles import AnneeScolaire, Classe, DocumentGenere, Etablissement, Referentiel
from . import cahier
from . import calendrier as cal
from . import etablissements as etabs
from . import generateur as gen
from . import suivi, tableau
from .annee import lire_profil
from .pdf import (
    BLEU, BLEU_CLAIR, ORANGE, ROUGE, TEXTE_2, VERT, DocumentPDF, nom_de_fichier, propre,
)  # fmt: skip

PARTIES = {
    "tableau": "Tableau de bord (jauges, heures, alertes, chiffres clés)",
    "suivi": "Suivi du référentiel (par bloc et par activité)",
    "cahier": "Cahier de textes (séances faites, annulations et motifs)",
    "calendrier": "Calendrier & stages (PFMP, heures prévues)",
}
PERIODES = {"remplacement": "Depuis le début du remplacement", "mois": "Ce mois-ci", "trimestre": "Ce trimestre", "dates": "Dates personnalisées"}
MODELES = {
    "complet": "Bilan complet",
    "passation": "Passation au titulaire (fin de remplacement)",
    "direction": "Pour la direction / l'inspection",
}
TITRES_PARTIES = {"tableau": "Tableau de bord", "suivi": "Suivi du référentiel", "cahier": "Cahier de textes", "calendrier": "Calendrier & stages"}


def _h(minutes: int) -> str:
    return format_fr.duree(minutes) if minutes else "0 h"


def _pct(valeur: float) -> str:
    return f"{round(valeur)} %"


# --- Période ------------------------------------------------------------------------


def bornes(periode: str, debut_remplacement: date, fin_remplacement: date, aujourd_hui: date, debut: str = "", fin: str = "") -> tuple[date, date]:
    """Les dates de la période choisie, sans dépasser le remplacement."""
    if periode == "mois":
        premier = aujourd_hui.replace(day=1)
        dernier = cahier.bornes_mois(cahier.mois_de(aujourd_hui))[1]
        bornes_ = (premier, dernier)
    elif periode == "trimestre":
        mois = 3 * ((aujourd_hui.month - 1) // 3) + 1
        premier = date(aujourd_hui.year, mois, 1)
        suivant = date(aujourd_hui.year + (mois + 3 > 12), (mois + 2) % 12 + 1, 1)
        bornes_ = (premier, suivant - timedelta(days=1))
    elif periode == "dates":
        try:
            bornes_ = (date.fromisoformat(debut), date.fromisoformat(fin))
        except ValueError:
            bornes_ = (debut_remplacement, min(aujourd_hui, fin_remplacement))
    else:
        bornes_ = (debut_remplacement, min(max(aujourd_hui, debut_remplacement), fin_remplacement))
    premier, dernier = max(bornes_[0], debut_remplacement), min(bornes_[1], fin_remplacement)
    return (premier, dernier) if premier <= dernier else (dernier, premier)


# --- Parties ------------------------------------------------------------------------


def partie_tableau(pdf: DocumentPDF, session: Session, annee: AnneeScolaire, vue: tableau.Vue, debut: date, fin: date, aujourd_hui: date) -> None:
    tdb = tableau.construire(session, annee, vue, aujourd_hui)
    heures = cahier.heures_etablissement(session, vue.etablissement, debut, fin, vue.code)
    prevu = tableau.prevu(session, annee, vue, debut, fin).prevu
    haut = pdf.get_y()
    if tdb.compteurs:
        k = tdb.compteurs
        pdf.anneau(pdf.l_margin + 4, haut, 42, [(k.pct_moi, BLEU), (k.pct_titulaire, BLEU_CLAIR)], _pct(k.pct_fait), "du référentiel")
        pdf.set_xy(pdf.l_margin + 50, haut + 6)
        pdf.set_font("Inter", "B", 10)
        pdf.cell(36, 6, "Référentiel", new_x="LMARGIN", new_y="NEXT")
        for libelle, valeur in (("Fait (titulaire)", k.pct_titulaire), ("Fait (moi)", k.pct_moi), ("Reste à faire", 100 - k.pct_fait)):
            pdf.set_x(pdf.l_margin + 50)
            pdf.set_font("Inter", "", 9)
            pdf.cell(36, 5, f"{libelle} · {_pct(valeur)}", new_x="LMARGIN", new_y="NEXT")
    gauche = pdf.l_margin + pdf.epw / 2 + 2
    pct = min(100.0, 100 * heures.total / prevu) if prevu else 0
    pdf.anneau(gauche, haut, 42, [(pct, VERT)], f"{round(heures.total / 60)} h", f"sur {_h(prevu)}")
    pdf.set_xy(gauche + 48, haut + 6)
    pdf.set_font("Inter", "B", 10)
    pdf.cell(0, 6, "Heures faites", new_x="LMARGIN", new_y="NEXT")
    libelles = {**cal.libelles_cles(vue.etablissement), "autre": "Sans classe précise"}
    for cle, minutes in sorted(heures.par_cle.items(), key=lambda e: libelles.get(e[0], e[0])):
        pdf.set_x(gauche + 48)
        pdf.set_font("Inter", "", 9)
        pdf.cell(0, 5, f"{libelles.get(cle, cle)} · {_h(minutes)}", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(haut + 48)
    pdf.mention(
        f"Reste {_h(tdb.restant)} jusqu'à la fin du remplacement, vacances et PFMP déduites"
        + (f", soit environ {_h(tdb.par_activite_restante)} par activité restante." if tdb.par_activite_restante else ".")
    )
    alertes = [("Retard sur le programme", r.texte, ORANGE) for r in tdb.retards]
    if tdb.equilibre:
        alertes.append(("Équilibre entre les groupes", tdb.equilibre.texte, BLEU))
    if tdb.a_valider:
        alertes.append(("À valider", f"{tdb.a_valider} séance(s) pas encore pointée(s) dans le cahier de textes.", VERT))
    for titre, texte, couleur in alertes:
        pdf.paragraphe(f"{titre} : {texte}", taille=9.5, couleur=couleur)
    pdf.ln(2)
    k = tdb.compteurs
    pdf.chiffres([
        ("Séances annulées (période)", str(heures.nb_annulees)),
        ("Activités terminées", f"{k.faites} / {k.total}" if k else "—"),
        ("Contrôles générés", str(tdb.controles)),
        ("Activités évaluées", _pct(100 * k.evaluees / k.total) if k and k.total else "—"),
    ])  # fmt: skip


def _cibles_suivi(classe: Classe, vue: tableau.Vue) -> list[tuple[str, int | str]]:
    """Colonnes du tableau des activités : le groupe choisi, ou chaque groupe puis la classe entière."""
    if vue.groupe_id:
        nom = next((g.nom for g in classe.groupes if g.id == vue.groupe_id), "Groupe")
        return [(nom, vue.groupe_id)]
    return [(g.nom, g.id) for g in classe.groupes] + [("Classe entière", suivi.VUE_CLASSE)]


def partie_suivi(pdf: DocumentPDF, session: Session, vue: tableau.Vue, detail: str = "complet", bloc: str | None = None) -> None:
    classe = vue.classe
    referentiel = session.get(Referentiel, classe.referentiel_id) if classe.referentiel_id else None
    if referentiel is None:
        pdf.mention("Aucun référentiel n'est associé à cette classe.")
        return
    pdf.mention(f"{referentiel.nom} · {referentiel.intitule}")
    blocs = [b for b in referentiel.blocs if bloc in (None, "tous", b.code)]
    for b in blocs:
        k = suivi.compter(suivi.etats(session, classe, vue.vue_suivi, list(b.activites)).values())
        pdf.set_font("Inter", "", 9.5)
        pdf.cell(pdf.epw - 20, 5, propre(f"{b.code} · {b.intitule}"))
        pdf.set_font("Inter", "B", 9.5)
        pdf.cell(20, 5, _pct(k.pct_fait), align="R", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)
        pdf.barre(pdf.epw, [(k.pct_titulaire, BLEU_CLAIR), (k.pct_moi, BLEU)])
        pdf.ln(1)
    pdf.mention("Bleu clair : fait par le titulaire · bleu : fait par moi.")
    if detail == "direction":
        return
    activites = [a for b in blocs for a in b.activites]
    cibles = _cibles_suivi(classe, vue)
    etats = {cle: suivi.etats(session, classe, cle, activites) for _, cle in cibles}
    lignes = []
    for a in activites:
        if detail == "passation" and all(etats[cle][a.id].statut in suivi.FAITS for _, cle in cibles):
            continue  # passation : ce qui reste à faire
        ligne = [a.code, a.intitule] + [suivi.LIBELLES[etats[cle][a.id].statut] for _, cle in cibles]
        ligne.append("oui" if etats[cibles[-1][1]][a.id].evaluee else "non")
        lignes.append(ligne)
    if detail == "passation":
        pdf.paragraphe("Activités qui restent à faire ou à terminer :", taille=10, gras=True)
    largeur_statut = 18 if len(cibles) > 1 else 24
    pdf.tableau(
        ["Code", "Activité"] + [nom for nom, _ in cibles] + ["Évaluée"],
        lignes,
        largeurs=[10, max(40, 100 - largeur_statut * len(cibles) - 12)] + [largeur_statut] * len(cibles) + [12],
        vide="Toutes les activités sont faites.",
    )


def partie_cahier(pdf: DocumentPDF, session: Session, etablissement: Etablissement, debut: date | None, fin: date | None,
                  pour: str, detail: str = "complet") -> None:  # fmt: skip
    occurrences = cahier.occurrences(session, etablissement, None, debut, fin, pour)
    evenements = cahier.evenements(session, etablissement, debut, fin, pour)
    heures = cahier.compter_heures(occurrences, evenements)
    noms = cahier.libelles_pour(etablissement)
    pdf.chiffres([
        ("Séances faites", f"{heures.nb_faites} · {_h(heures.faites)}"),
        ("Séances annulées", f"{heures.nb_annulees} · {_h(heures.annulees)}"),
        ("Hors emploi du temps (comptées)", _h(heures.hors_edt)),
        ("Pas encore pointées", str(heures.nb_a_valider)),
    ])  # fmt: skip
    if detail == "direction":
        motifs: dict[str, int] = {}
        for o in occurrences:
            if o.statut == cahier.ANNULEE:
                motifs[cahier.MOTIFS.get(o.motif, "Autre")] = motifs.get(cahier.MOTIFS.get(o.motif, "Autre"), 0) + 1
        if motifs:
            pdf.mention("Annulations : " + ", ".join(f"{m} ({n})" for m, n in sorted(motifs.items())) + ".")
        return
    faites = [o for o in occurrences if o.statut == cahier.FAITE]
    if detail == "passation":
        faites = faites[-10:]
        pdf.paragraphe("Dernières séances faites :", taille=10, gras=True)
    pdf.tableau(
        ["Date", "Horaires", "Pour", "Durée", "Ce qui a été fait"],
        [[cahier.jour_court(o.date_seance), cahier.horaires(o), noms.get((o.classe_id, o.groupe_id), ""), _h(cahier.duree(o)),
          " · ".join(t for t in (cahier.ce_qui_a_ete_fait(session, o), o.resume, "en partie" if o.avancement == cahier.PARTIE else "") if t)]
         for o in faites],  # fmt: skip
        largeurs=(14, 16, 14, 10, 46),
        vide="Aucune séance faite sur la période.",
    )
    annulees = [o for o in occurrences if o.statut == cahier.ANNULEE]
    pdf.paragraphe("Séances annulées", taille=10, gras=True)
    pdf.tableau(
        ["Date", "Horaires", "Pour", "Durée", "Motif"],
        [[cahier.jour_court(o.date_seance), cahier.horaires(o), noms.get((o.classe_id, o.groupe_id), ""), _h(cahier.duree(o)),
          " · ".join(t for t in (cahier.MOTIFS.get(o.motif, "Autre"), o.resume) if t)] for o in annulees],  # fmt: skip
        largeurs=(14, 16, 14, 10, 46),
        vide="Aucune séance annulée sur la période.",
    )
    pdf.paragraphe("Hors emploi du temps", taille=10, gras=True)
    pdf.tableau(
        ["Date", "Type", "Pour", "Durée", "Compté", "Note"],
        [[cahier.jour_court(e.date_evenement), cahier.libelle_evenement(e), noms.get((e.classe_id, e.groupe_id), "") if e.classe_id else "",
          _h(e.duree_min), "oui" if e.compte_dans_heures else "non", e.note] for e in evenements],  # fmt: skip
        largeurs=(14, 22, 14, 10, 10, 30),
        vide="Aucun événement hors emploi du temps sur la période.",
    )


def partie_calendrier(pdf: DocumentPDF, session: Session, annee: AnneeScolaire, etablissement: Etablissement, detail: str = "complet") -> None:
    debut, fin = cal.bornes_remplacement(session, annee, etablissement)
    bilan = cal.bilan_etablissement(session, annee, etablissement)
    pdf.paragraphe(
        f"Remplacement du {format_fr.jour(debut)} au {format_fr.jour(fin)}"
        + (" (fin pas encore connue : calcul jusqu'à la fin de l'année scolaire)" if etablissement.fin_inconnue or not etablissement.date_fin else "") + ".",
        taille=10,
    )
    pdf.tableau(
        ["Calcul des heures prévues", "Heures"],
        [["Emploi du temps sur la période", _h(bilan.brut)], ["Vacances, jours fériés, jours sans cours", f"− {_h(bilan.vacances)}"],
         ["PFMP et périodes sans cours", f"− {_h(bilan.periodes)}"], ["Heures prévues", _h(bilan.prevu)]],  # fmt: skip
        largeurs=(3, 1),
        alignements=("LEFT", "RIGHT"),
    )
    if detail == "direction":
        return
    libelles = dict(cal.choix_pour(etablissement))
    periodes = cal.periodes_etablissement(session, etablissement)
    pdf.paragraphe("Stages (PFMP) et périodes sans cours", taille=10, gras=True)
    pdf.tableau(
        ["Période", "Pour", "Du", "Au", "Heures déduites"],
        [[p.libelle, libelles.get(f"g:{p.groupe_id}" if p.groupe_id else f"c:{p.classe_id}", ""), cahier.jour_court(p.date_debut),
          cahier.jour_court(p.date_fin), _h(bilan.par_periode.get(p.id, 0))] for p in periodes],  # fmt: skip
        largeurs=(26, 20, 14, 14, 16),
        vide="Aucune période sans cours.",
    )
    pdf.paragraphe("Vacances scolaires et jours sans cours", taille=10, gras=True)
    pdf.tableau(
        ["Période", "Du", "Au"],
        [[v.libelle, format_fr.jour(v.date_debut), format_fr.jour(v.date_fin)] for v in cal.jours_sans_cours(session, annee)],
        largeurs=(3, 2, 2),
        vide="Aucune vacance enregistrée.",
    )


def partie_documents(pdf: DocumentPDF, session: Session) -> None:
    documents = list(session.exec(select(DocumentGenere).order_by(DocumentGenere.cree_le.desc())))
    pdf.tableau(
        ["Document", "Type", "Créé le"],
        [[d.titre, gen.resume(d), gen.date_courte(d)] for d in documents],
        largeurs=(5, 3, 1.4),
        vide="Aucun document généré.",
    )


# --- Bilan combiné ------------------------------------------------------------------


@dataclass
class Reglages:
    vue: str = ""
    parties: list[str] = field(default_factory=lambda: list(PARTIES))
    periode: str = "remplacement"
    debut: str = ""
    fin: str = ""
    modele: str = "complet"


def _sommaire(pdf: DocumentPDF, sections) -> None:
    pdf.set_xy(pdf.l_margin, pdf.t_margin + 4)
    pdf.set_font("Grotesk", "", 18)
    pdf.cell(0, 12, "Sommaire", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(4)
    pdf.set_font("Inter", "", 11)
    for section in sections:
        pdf.cell(pdf.epw - 20, 8, propre(section.name), link=pdf.add_link(page=section.page_number))
        pdf.cell(20, 8, str(section.page_number), align="R", new_x="LMARGIN", new_y="NEXT")


def bilan(session: Session, emplacements: Emplacements, annee: AnneeScolaire, reglages: Reglages, aujourd_hui: date | None = None) -> Path:
    aujourd_hui = aujourd_hui or date.today()
    classes = etabs.classes_de_l_annee(session, annee)
    vue = tableau.lire_vue(classes, reglages.vue)
    if vue is None:
        raise ValueError("Aucune classe.")
    parties = [p for p in reglages.parties if p in PARTIES] or list(PARTIES)
    modele = reglages.modele if reglages.modele in MODELES else "complet"
    etablissement = vue.etablissement
    debut_rempl, fin_rempl = cal.bornes_remplacement(session, annee, etablissement)
    debut, fin = bornes(reglages.periode, debut_rempl, fin_rempl, aujourd_hui, reglages.debut, reglages.fin)
    profil = lire_profil(session)
    nom_vue = next((libelle for code, libelle in tableau.options_vues(classes) if code == vue.code), vue.classe.nom)
    periode_texte = f"du {format_fr.jour(debut)} au {format_fr.jour(fin)}"

    pdf = DocumentPDF(MODELES[modele], entete=f"{MODELES[modele]} · {nom_vue}", edite_le=aujourd_hui)
    # Page de garde
    pdf.add_page()
    pdf.set_y(70)
    pdf.set_font("Inter", "", 11)
    pdf.set_text_color(*TEXTE_2)
    pdf.cell(0, 6, propre(f"Année {annee.libelle}"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(22, 24, 29)
    pdf.set_font("Grotesk", "", 30)
    pdf.multi_cell(0, 14, propre(MODELES[modele]), new_x="LMARGIN", new_y="NEXT", align="L")
    pdf.ln(6)
    for libelle, valeur in (
        ("Établissement", f"{etablissement.nom}{' · ' + etablissement.ville if etablissement.ville else ''}"),
        ("Classe", nom_vue),
        ("Enseignant", " · ".join(x for x in (profil["nom"], profil["matiere"]) if x)),
        ("Période", periode_texte[0].upper() + periode_texte[1:]),
        ("Édité le", format_fr.jour(aujourd_hui)),
    ):
        pdf.set_font("Inter", "", 10)
        pdf.set_text_color(*TEXTE_2)
        pdf.cell(40, 8, libelle)
        pdf.set_text_color(22, 24, 29)
        pdf.set_font("Inter", "B", 11)
        pdf.cell(0, 8, propre(valeur), new_x="LMARGIN", new_y="NEXT")
    pdf.partie = "Sommaire"
    pdf.add_page()
    pdf.partie = TITRES_PARTIES[parties[0]]  # en-tête de la page qui suit le sommaire
    pdf.insert_toc_placeholder(_sommaire)  # réserve la page 2 et ouvre la suivante

    detail = modele
    for rang, code in enumerate(parties):
        pdf.partie = TITRES_PARTIES[code]
        if rang:
            pdf.add_page()
        pdf.start_section(TITRES_PARTIES[code])
        pdf.titre(TITRES_PARTIES[code], surtitre=f"{nom_vue} · {periode_texte if code in ('tableau', 'cahier') else 'situation au ' + format_fr.jour(aujourd_hui)}")
        if code == "tableau":
            partie_tableau(pdf, session, annee, vue, debut, fin, aujourd_hui)
        elif code == "suivi":
            partie_suivi(pdf, session, vue, detail)
        elif code == "cahier":
            partie_cahier(pdf, session, etablissement, debut, fin, vue.code, detail)
        elif code == "calendrier":
            partie_calendrier(pdf, session, annee, etablissement, detail)
    if modele == "passation":
        pdf.partie = "Documents générés"
        pdf.add_page()
        pdf.start_section("Documents générés")
        pdf.titre("Documents générés", surtitre="Exercices, fiches et contrôles préparés pendant le remplacement")
        partie_documents(pdf, session)
    prefixe = {"complet": "Bilan", "passation": "Passation", "direction": "Bilan_direction"}[modele]
    return pdf.enregistrer(emplacements, nom_de_fichier(prefixe, nom_vue.split(" · ")[0], debut.isoformat(), "au", fin.isoformat()))


# --- Exports d'un écran -------------------------------------------------------------


def export_suivi(session: Session, emplacements: Emplacements, annee: AnneeScolaire, vue: tableau.Vue, bloc: str, aujourd_hui: date | None = None) -> Path:
    aujourd_hui = aujourd_hui or date.today()
    nom_vue = vue.classe.nom + (f" · {next(g.nom for g in vue.classe.groupes if g.id == vue.groupe_id)}" if vue.groupe_id else " · classe entière")
    titre = "Suivi du référentiel"
    pdf = DocumentPDF(titre, entete=f"{titre} · {nom_vue}", edite_le=aujourd_hui)
    pdf.add_page()
    pdf.titre(titre, surtitre=f"{vue.etablissement.nom} · {nom_vue}{' · bloc ' + bloc if bloc not in ('', 'tous') else ''} · situation au {format_fr.jour(aujourd_hui)}")
    partie_suivi(pdf, session, vue, "complet", bloc)
    return pdf.enregistrer(emplacements, nom_de_fichier("Suivi", nom_vue, "" if bloc in ("", "tous") else bloc, aujourd_hui.isoformat()))


def export_cahier(session: Session, emplacements: Emplacements, etablissement: Etablissement, pour: str, mois: str, aujourd_hui: date | None = None) -> Path:
    aujourd_hui = aujourd_hui or date.today()
    debut, fin = cahier.bornes_mois(mois) if mois not in ("", cahier.TOUS) else (None, None)
    pour_texte = dict(cal.choix_pour(etablissement)).get(pour, "")
    titre = "Cahier de textes"
    pdf = DocumentPDF(titre, entete=f"{titre} · {etablissement.nom}", edite_le=aujourd_hui)
    pdf.add_page()
    periode = cahier.nom_mois(mois) if debut else "toute l'année"
    pdf.titre(titre, surtitre=" · ".join(x for x in (etablissement.nom, pour_texte, periode) if x))
    partie_cahier(pdf, session, etablissement, debut, fin, pour)
    return pdf.enregistrer(emplacements, nom_de_fichier("Cahier_de_textes", etablissement.nom, pour_texte, mois if debut else "annee"))


def export_calendrier(session: Session, emplacements: Emplacements, annee: AnneeScolaire, etablissement: Etablissement, aujourd_hui: date | None = None) -> Path:
    aujourd_hui = aujourd_hui or date.today()
    titre = "Calendrier & stages"
    pdf = DocumentPDF(titre, entete=f"{titre} · {etablissement.nom}", edite_le=aujourd_hui)
    pdf.add_page()
    pdf.titre(titre, surtitre=f"{etablissement.nom} · Année {annee.libelle}")
    partie_calendrier(pdf, session, annee, etablissement)
    return pdf.enregistrer(emplacements, nom_de_fichier("Calendrier", etablissement.nom, annee.libelle))
