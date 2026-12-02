"""Accès à l'IA (API Claude d'Anthropic). Toutes les fonctions IA passent par ce module.

- La clé API de l'utilisateur est rangée dans `<dossier de données>/.env`, jamais dans le code
  ni dans les sauvegardes. Sans clé, les fonctions IA sont grisées.
- Les consignes données à l'IA sont dans `prompts/` (un fichier par fonction).
- Quand l'application doit exploiter la réponse, elle est demandée au format JSON (schéma imposé).
- Les erreurs (pas de clé, pas de connexion, quota…) deviennent un message en français.
- Aucun nom d'élève n'est envoyé : l'application n'en stocke pas.
"""

import json
import os
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import anthropic

from ..config import Emplacements

MODELE = "claude-opus-5-5"
# Si un filtre de sécurité de l'API refuse une demande (cela arrive parfois à tort), l'API la
# rejoue elle-même sur le modèle de secours qu'elle recommande (paramètre « fallbacks »).
BETAS = ["server-side-fallback-2026-07-01"]
VARIABLE_CLE = "ANTHROPIC_API_KEY"
DOSSIER_PROMPTS = Path(__file__).resolve().parent.parent / "prompts"
URL_CONSOLE = "https://console.anthropic.com/settings/keys"


class ErreurIA(Exception):
    """L'IA n'a pas pu répondre. Le message s'adresse à l'utilisateur."""


class SansCle(ErreurIA):
    def __init__(self) -> None:
        super().__init__("Ajoute ta clé API Claude dans Paramètres pour utiliser les fonctions IA.")


# --- Clé API ------------------------------------------------------------------------


def lire_cle(emplacements: Emplacements) -> str:
    try:
        lignes = emplacements.secrets.read_text(encoding="utf-8").splitlines()
    except OSError:
        return ""
    for ligne in lignes:
        nom, _, valeur = ligne.partition("=")
        if nom.strip() == VARIABLE_CLE:
            return valeur.strip().strip('"').strip("'")
    return ""


def enregistrer_cle(emplacements: Emplacements, cle: str) -> None:
    cle = (cle or "").strip()
    if not cle:
        raise ErreurIA("Colle ta clé API (elle commence par « sk-ant- »).")
    if any(c.isspace() for c in cle) or len(cle) > 300:
        raise ErreurIA("Cette clé ne semble pas valide : vérifie que tu l'as copiée en entier, sans espace.")
    chemin = emplacements.secrets
    chemin.write_text(f"{VARIABLE_CLE}={cle}\n", encoding="utf-8")
    try:
        os.chmod(chemin, 0o600)  # lisible par toi seul
    except OSError:
        pass


def supprimer_cle(emplacements: Emplacements) -> None:
    emplacements.secrets.unlink(missing_ok=True)


def disponible(emplacements: Emplacements) -> bool:
    return bool(lire_cle(emplacements))


def cle_masquee(cle: str) -> str:
    """« sk-ant-…a1b2 » : pour montrer quelle clé est enregistrée sans l'afficher."""
    return f"{cle[:7]}…{cle[-4:]}" if len(cle) > 12 else "…"


# --- Images -------------------------------------------------------------------------

TYPES_IMAGES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}
TAILLE_IMAGE_MAX = 5 * 1024 * 1024


def bloc_image(contenu: bytes, nom: str) -> dict:
    """Une photo à envoyer à l'IA (JPEG, PNG, WebP ou GIF, 5 Mo au plus)."""
    import base64

    extension = Path(nom or "").suffix.lower()
    if extension not in TYPES_IMAGES:
        raise ErreurIA("Envoie une photo au format JPEG ou PNG. (Sur iPhone, une capture d'écran ou un export en JPEG convient.)")
    if len(contenu) > TAILLE_IMAGE_MAX:
        raise ErreurIA("Cette photo est trop lourde (5 Mo au plus). Réduis sa taille ou fais une capture d'écran.")
    if not contenu:
        raise ErreurIA("Le fichier envoyé est vide.")
    return {"type": "image", "source": {"type": "base64", "media_type": TYPES_IMAGES[extension], "data": base64.standard_b64encode(contenu).decode("ascii")}}


def est_une_image(nom: str) -> bool:
    return Path(nom or "").suffix.lower() in TYPES_IMAGES


# --- Appels -------------------------------------------------------------------------


@cache
def consigne(nom: str) -> str:
    """Le contenu de prompts/<nom>.md."""
    return (DOSSIER_PROMPTS / f"{nom}.md").read_text(encoding="utf-8").strip()


@dataclass
class Reponse:
    texte: str
    donnees: Any = None  # le JSON décodé, si un schéma était demandé
    modele: str = MODELE


def _client(cle: str) -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=cle, max_retries=2, timeout=600.0)


def _executer(cle: str, parametres: dict) -> Any:
    """Le seul endroit qui appelle l'API (les tests le remplacent par une fausse réponse)."""
    with _client(cle).beta.messages.stream(**parametres) as flux:
        return flux.get_final_message()


def _message_erreur(erreur: Exception) -> str:
    if isinstance(erreur, anthropic.AuthenticationError):
        return "Ta clé API n'est pas acceptée. Vérifie-la dans Paramètres (elle a peut-être été supprimée de ton compte)."
    if isinstance(erreur, anthropic.PermissionDeniedError):
        return "Ta clé API n'a pas accès à ce modèle. Vérifie ton compte sur la console Anthropic."
    if isinstance(erreur, anthropic.RateLimitError):
        return "Trop de demandes en peu de temps, ou limite de ton compte atteinte. Réessaie dans une minute."
    if isinstance(erreur, anthropic.BadRequestError):
        detail = getattr(erreur, "message", "") or str(erreur)
        return f"La demande a été refusée par le service (crédit épuisé ou demande trop longue ?). Détail : {detail}"
    if isinstance(erreur, anthropic.APIStatusError):
        if erreur.status_code >= 500:
            return "Le service de l'IA est momentanément surchargé ou indisponible. Réessaie dans quelques minutes."
        return f"Le service de l'IA a renvoyé une erreur ({erreur.status_code})."
    if isinstance(erreur, anthropic.APITimeoutError):
        return "L'IA a mis trop de temps à répondre. Réessaie, éventuellement avec une demande plus courte."
    if isinstance(erreur, anthropic.APIConnectionError):
        return "Pas de connexion Internet (ou le service est injoignable). Les fonctions IA ont besoin d'Internet."
    return "L'IA n'a pas pu répondre."


def appeler(
    emplacements: Emplacements,
    nom_consigne: str,
    contenu: str | list[dict],
    schema: dict | None = None,
    effort: str = "medium",
    max_tokens: int = 64000,
) -> Reponse:
    """Envoie une demande à l'IA avec la consigne prompts/<nom_consigne>.md.

    contenu : le texte de la demande, ou une liste de blocs (texte, image…).
    schema : si fourni, la réponse est un JSON conforme, renvoyé décodé dans Reponse.donnees.
    """
    cle = lire_cle(emplacements)
    if not cle:
        raise SansCle()
    output_config: dict[str, Any] = {"effort": effort}
    if schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    parametres = {
        "model": MODELE,
        "max_tokens": max_tokens,
        "system": consigne(nom_consigne),
        "messages": [{"role": "user", "content": contenu}],
        "output_config": output_config,
        "betas": BETAS,
        "fallbacks": "default",
    }
    try:
        message = _executer(cle, parametres)
    except anthropic.AnthropicError as erreur:
        raise ErreurIA(_message_erreur(erreur)) from erreur
    if message.stop_reason == "refusal":
        raise ErreurIA("L'IA a refusé de traiter cette demande. Reformule-la, ou retire ce qui pourrait prêter à confusion.")
    if message.stop_reason == "max_tokens":
        raise ErreurIA("La réponse était trop longue et a été coupée. Demande un document plus court.")
    texte = "".join(bloc.text for bloc in message.content if getattr(bloc, "type", "") == "text").strip()
    donnees = None
    if schema is not None:
        try:
            donnees = json.loads(texte)
        except json.JSONDecodeError as erreur:
            raise ErreurIA("La réponse de l'IA est illisible. Réessaie.") from erreur
    return Reponse(texte, donnees, getattr(message, "model", MODELE))


def tester_cle(cle: str) -> None:
    """Vérifie la clé sans rien générer (lecture des informations du modèle, gratuite)."""
    cle = (cle or "").strip()
    if not cle:
        raise SansCle()
    try:
        _client(cle).models.retrieve(MODELE)
    except anthropic.AnthropicError as erreur:
        raise ErreurIA(_message_erreur(erreur)) from erreur
