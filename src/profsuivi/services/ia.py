"""Accès à l'IA. Toutes les fonctions IA passent par ce module.

Deux sortes de services sont acceptées :
- **Claude** (Anthropic), recommandé : les consignes de `prompts/` ont été réglées pour lui ;
- **tout service « compatible OpenAI »** (Mistral, OpenAI, Google Gemini, OpenRouter, Ollama sur
  l'ordinateur…) : une adresse, un nom de modèle et, le plus souvent, une clé.

- Les réglages (clé, service, modèle) sont rangés dans `<dossier de données>/.env`, jamais dans
  le code ni dans les sauvegardes. Sans réglage, les fonctions IA sont grisées.
- Les consignes données à l'IA sont dans `prompts/` (un fichier par fonction).
- Quand l'application doit exploiter la réponse, elle est demandée au format JSON (schéma imposé).
- Les erreurs (pas de clé, pas de connexion, quota…) deviennent un message en français.
- Aucun nom d'élève n'est envoyé : l'application n'en stocke pas.
"""

import base64
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import anthropic

from ..config import Emplacements
from . import reseau

MODELE = "claude-opus-5-5"
# Si un filtre de sécurité de l'API Claude refuse une demande (cela arrive parfois à tort), l'API
# la rejoue elle-même sur le modèle de secours qu'elle recommande (paramètre « fallbacks »).
BETAS = ["server-side-fallback-2026-07-01"]
DOSSIER_PROMPTS = Path(__file__).resolve().parent.parent / "prompts"
URL_CONSOLE = "https://console.anthropic.com/settings/keys"

ANTHROPIC, COMPATIBLE = "anthropic", "compatible"
FOURNISSEURS = {ANTHROPIC: "Claude (Anthropic)", COMPATIBLE: "Autre service compatible OpenAI"}
VARIABLE_CLE = "ANTHROPIC_API_KEY"
VARIABLE_FOURNISSEUR = "PROFSUIVI_IA_FOURNISSEUR"
VARIABLE_URL = "PROFSUIVI_IA_URL"
VARIABLE_MODELE = "PROFSUIVI_IA_MODELE"
VARIABLE_CLE_COMPATIBLE = "PROFSUIVI_IA_CLE"

# Adresses des services compatibles les plus courants (le nom du modèle se choisit chez chacun).
SERVICES = {
    "mistral": ("Mistral (France)", "https://api.mistral.ai/v1"),
    "openai": ("OpenAI (ChatGPT)", "https://api.openai.com/v1"),
    "gemini": ("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai"),
    "openrouter": ("OpenRouter (nombreux modèles)", "https://openrouter.ai/api/v1"),
    "ollama": ("Ollama (IA installée sur cet ordinateur)", "http://localhost:11434/v1"),
}


class ErreurIA(Exception):
    """L'IA n'a pas pu répondre. Le message s'adresse à l'utilisateur."""


class SansCle(ErreurIA):
    def __init__(self) -> None:
        super().__init__("Configure l'IA (service et clé API) dans Paramètres pour utiliser les fonctions IA.")


# --- Réglages -----------------------------------------------------------------------


@dataclass(frozen=True)
class Reglages:
    fournisseur: str = ANTHROPIC
    cle: str = ""
    url: str = ""
    modele: str = ""

    @property
    def complets(self) -> bool:
        if self.fournisseur == COMPATIBLE:
            return bool(self.url and self.modele)  # la clé est facultative (Ollama sur l'ordinateur)
        return bool(self.cle)

    @property
    def nom_modele(self) -> str:
        return self.modele if self.fournisseur == COMPATIBLE else MODELE


def _lire_env(emplacements: Emplacements) -> dict[str, str]:
    try:
        lignes = emplacements.secrets.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    valeurs = {}
    for ligne in lignes:
        nom, egal, valeur = ligne.partition("=")
        if egal and nom.strip():
            valeurs[nom.strip()] = valeur.strip().strip('"').strip("'")
    return valeurs


def _ecrire_env(emplacements: Emplacements, valeurs: dict[str, str]) -> None:
    chemin = emplacements.secrets
    lignes = [f"{nom}={valeur}" for nom, valeur in valeurs.items() if valeur]
    if not lignes:
        chemin.unlink(missing_ok=True)
        return
    chemin.write_text("\n".join(lignes) + "\n", encoding="utf-8")
    try:
        os.chmod(chemin, 0o600)  # lisible par toi seul
    except OSError:
        pass


def lire_reglages(emplacements: Emplacements) -> Reglages:
    env = _lire_env(emplacements)
    if env.get(VARIABLE_FOURNISSEUR) == COMPATIBLE:
        return Reglages(COMPATIBLE, env.get(VARIABLE_CLE_COMPATIBLE, ""), env.get(VARIABLE_URL, ""), env.get(VARIABLE_MODELE, ""))
    return Reglages(ANTHROPIC, env.get(VARIABLE_CLE, ""))


def lire_cle(emplacements: Emplacements) -> str:
    """La clé Claude enregistrée (vide si aucune)."""
    return _lire_env(emplacements).get(VARIABLE_CLE, "")


def _verifier_cle(cle: str, obligatoire: bool = True) -> str:
    cle = (cle or "").strip()
    if not cle and obligatoire:
        raise ErreurIA("Colle ta clé API.")
    if any(c.isspace() for c in cle) or len(cle) > 500:
        raise ErreurIA("Cette clé ne semble pas valide : vérifie que tu l'as copiée en entier, sans espace.")
    return cle


def enregistrer_cle(emplacements: Emplacements, cle: str) -> None:
    """Utiliser Claude avec cette clé."""
    env = _lire_env(emplacements)
    env[VARIABLE_CLE] = _verifier_cle(cle)
    env[VARIABLE_FOURNISSEUR] = ANTHROPIC
    _ecrire_env(emplacements, env)


def enregistrer_compatible(emplacements: Emplacements, url: str, modele: str, cle: str = "") -> None:
    """Utiliser un service compatible OpenAI : adresse (…/v1), nom du modèle, clé éventuelle.

    Une clé laissée vide garde celle déjà enregistrée pour ce service.
    """
    url = (url or "").strip().rstrip("/")
    if not re.match(r"^https?://[^\s/]+", url):
        raise ErreurIA("Indique l'adresse du service, par exemple https://api.mistral.ai/v1.")
    if url.startswith("http://") and not re.match(r"^http://(localhost|127\.0\.0\.1|\[::1\])(:|/|$)", url):
        raise ErreurIA("Pour un service en ligne, l'adresse doit commencer par https:// (ta clé ne doit pas circuler en clair).")
    modele = " ".join((modele or "").split())
    if not modele or len(modele) > 200:
        raise ErreurIA("Indique le nom du modèle à utiliser (il figure dans la documentation du service).")
    env = _lire_env(emplacements)
    nouvelle = _verifier_cle(cle, obligatoire=False)
    env.update({VARIABLE_FOURNISSEUR: COMPATIBLE, VARIABLE_URL: url, VARIABLE_MODELE: modele})
    if nouvelle:
        env[VARIABLE_CLE_COMPATIBLE] = nouvelle
    _ecrire_env(emplacements, env)


def supprimer_cle(emplacements: Emplacements) -> None:
    """Efface tous les réglages de l'IA (clés comprises)."""
    emplacements.secrets.unlink(missing_ok=True)


def disponible(emplacements: Emplacements) -> bool:
    return lire_reglages(emplacements).complets


def cle_masquee(cle: str) -> str:
    """« sk-ant-…a1b2 » : pour montrer quelle clé est enregistrée sans l'afficher."""
    return f"{cle[:7]}…{cle[-4:]}" if len(cle) > 12 else ("…" if cle else "")


# --- Images -------------------------------------------------------------------------

TYPES_IMAGES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}
TAILLE_IMAGE_MAX = 5 * 1024 * 1024


def bloc_image(contenu: bytes, nom: str) -> dict:
    """Une photo à envoyer à l'IA (JPEG, PNG, WebP ou GIF, 5 Mo au plus)."""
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


def appeler(
    emplacements: Emplacements,
    nom_consigne: str,
    contenu: str | list[dict],
    schema: dict | None = None,
    effort: str = "medium",
    max_tokens: int = 64000,
) -> Reponse:
    """Envoie une demande à l'IA configurée, avec la consigne prompts/<nom_consigne>.md.

    contenu : le texte de la demande, ou une liste de blocs (texte, image…).
    schema : si fourni, la réponse est un JSON conforme, renvoyé décodé dans Reponse.donnees.
    """
    reglages = lire_reglages(emplacements)
    if not reglages.complets:
        raise SansCle()
    if reglages.fournisseur == COMPATIBLE:
        return _appeler_compatible(reglages, nom_consigne, contenu, schema)
    return _appeler_claude(reglages.cle, nom_consigne, contenu, schema, effort, max_tokens)


def _decoder(texte: str, schema: dict | None) -> Any:
    if schema is None:
        return None
    try:
        return json.loads(texte)
    except json.JSONDecodeError:
        pass
    # Certains modèles entourent le JSON de texte ou de ```json … ``` : on garde l'objet.
    debut, fin = texte.find("{"), texte.rfind("}")
    if debut >= 0 and fin > debut:
        try:
            return json.loads(texte[debut : fin + 1])
        except json.JSONDecodeError:
            pass
    raise ErreurIA("La réponse de l'IA est illisible. Réessaie.")


# --- Claude (SDK officiel d'Anthropic) ----------------------------------------------


def _client(cle: str) -> anthropic.Anthropic:
    return anthropic.Anthropic(api_key=cle, max_retries=2, timeout=600.0)


def _executer(cle: str, parametres: dict) -> Any:
    """Le seul endroit qui appelle l'API Claude (les tests le remplacent par une fausse réponse)."""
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


def _appeler_claude(cle: str, nom_consigne: str, contenu: str | list[dict], schema: dict | None, effort: str, max_tokens: int) -> Reponse:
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
    return Reponse(texte, _decoder(texte, schema), getattr(message, "model", MODELE))


# --- Services compatibles OpenAI (« chat completions ») -----------------------------


class ErreurHTTP(Exception):
    def __init__(self, statut: int, detail: str = "") -> None:
        super().__init__(f"{statut} {detail}")
        self.statut, self.detail = statut, detail


def _requete(reglages: Reglages, chemin: str, corps: dict | None = None, delai: float = 600.0) -> dict:
    """Le seul endroit qui appelle un service compatible (les tests le remplacent)."""
    en_tetes = {"Content-Type": "application/json", "User-Agent": "ProfSuivi"}
    if reglages.cle:
        en_tetes["Authorization"] = f"Bearer {reglages.cle}"
    donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
    requete = urllib.request.Request(f"{reglages.url}{chemin}", data=donnees, headers=en_tetes, method="POST" if corps is not None else "GET")
    try:
        with reseau.ouvrir(requete, timeout=delai) as reponse:
            return json.load(reponse)
    except urllib.error.HTTPError as erreur:
        try:
            detail = erreur.read().decode("utf-8", "replace")[:500]
        except OSError:
            detail = ""
        raise ErreurHTTP(erreur.code, detail) from erreur


def _message_erreur_http(erreur: Exception) -> str:
    if isinstance(erreur, ErreurHTTP):
        if erreur.statut in (401, 403):
            return "Ta clé API n'est pas acceptée par ce service. Vérifie-la dans Paramètres."
        if erreur.statut == 404:
            return "Service ou modèle introuvable : vérifie l'adresse du service et le nom du modèle dans Paramètres."
        if erreur.statut == 429:
            return "Trop de demandes en peu de temps, ou limite (crédit) de ton compte atteinte. Réessaie plus tard."
        if erreur.statut >= 500:
            return "Le service de l'IA est momentanément indisponible. Réessaie dans quelques minutes."
        return f"Le service a refusé la demande ({erreur.statut}). {erreur.detail[:200]}".strip()
    if isinstance(erreur, TimeoutError):
        return "L'IA a mis trop de temps à répondre. Réessaie, éventuellement avec une demande plus courte."
    return "Le service de l'IA est injoignable (pas de connexion Internet, ou adresse incorrecte ?)."


def _contenu_compatible(contenu: str | list[dict]) -> str | list[dict]:
    """Traduit les blocs (texte, image) au format des services compatibles OpenAI."""
    if isinstance(contenu, str):
        return contenu
    traduits = []
    for bloc in contenu:
        if bloc.get("type") == "image":
            source = bloc["source"]
            traduits.append({"type": "image_url", "image_url": {"url": f"data:{source['media_type']};base64,{source['data']}"}})
        else:
            traduits.append({"type": "text", "text": bloc.get("text", "")})
    return traduits


def _appeler_compatible(reglages: Reglages, nom_consigne: str, contenu: str | list[dict], schema: dict | None) -> Reponse:
    systeme = consigne(nom_consigne)
    corps: dict[str, Any] = {"model": reglages.modele, "messages": [{"role": "system", "content": systeme}, {"role": "user", "content": _contenu_compatible(contenu)}]}
    if schema is not None:
        corps["response_format"] = {"type": "json_schema", "json_schema": {"name": "reponse", "schema": schema, "strict": True}}
    try:
        try:
            reponse = _requete(reglages, "/chat/completions", corps)
        except ErreurHTTP as erreur:
            if schema is None or erreur.statut not in (400, 422):
                raise
            # Le service ne connaît pas le format JSON imposé : on le décrit dans la consigne.
            corps.pop("response_format")
            corps["messages"][0]["content"] = (
                systeme + "\n\nRéponds uniquement par un objet JSON (sans aucun texte autour) conforme à ce schéma JSON :\n"
                + json.dumps(schema, ensure_ascii=False)
            )
            reponse = _requete(reglages, "/chat/completions", corps)
    except (ErreurHTTP, OSError, ValueError) as erreur:
        raise ErreurIA(_message_erreur_http(erreur)) from erreur
    try:
        choix = reponse["choices"][0]
        texte = choix["message"].get("content") or ""
    except (KeyError, IndexError, TypeError, AttributeError) as erreur:
        raise ErreurIA("La réponse du service est inattendue : vérifie qu'il est bien compatible OpenAI.") from erreur
    if isinstance(texte, list):  # certains services renvoient des morceaux
        texte = "".join(m.get("text", "") for m in texte if isinstance(m, dict))
    if choix.get("finish_reason") == "length":
        raise ErreurIA("La réponse était trop longue et a été coupée. Demande un document plus court.")
    if choix.get("finish_reason") == "content_filter" or (choix["message"].get("refusal") and not texte):
        raise ErreurIA("L'IA a refusé de traiter cette demande. Reformule-la.")
    texte = texte.strip()
    return Reponse(texte, _decoder(texte, schema), str(reponse.get("model") or reglages.modele))


# --- Test des réglages --------------------------------------------------------------


def tester(emplacements: Emplacements) -> str:
    """Vérifie les réglages et renvoie un message. Claude : lecture du modèle (gratuite).
    Service compatible : liste des modèles, ou une toute petite demande si le service n'en a pas."""
    reglages = lire_reglages(emplacements)
    if not reglages.complets:
        raise SansCle()
    if reglages.fournisseur == ANTHROPIC:
        try:
            _client(reglages.cle).models.retrieve(MODELE)
        except anthropic.AnthropicError as erreur:
            raise ErreurIA(_message_erreur(erreur)) from erreur
        return f"ProfSuivi peut utiliser le modèle {MODELE}."
    try:
        modeles = _requete(reglages, "/models", delai=20)
        noms = {str(m.get("id", "")) for m in modeles.get("data", []) if isinstance(m, dict)}
        if noms and reglages.modele not in noms and not any(n.endswith("/" + reglages.modele) for n in noms):
            raise ErreurIA(f"Le service répond, mais ne propose pas le modèle « {reglages.modele} ». Vérifie son nom exact.")
    except ErreurHTTP as erreur:
        if erreur.statut not in (404, 405):
            raise ErreurIA(_message_erreur_http(erreur)) from erreur
        try:  # pas de liste des modèles : une demande minuscule
            _requete(reglages, "/chat/completions", {"model": reglages.modele, "messages": [{"role": "user", "content": "Réponds OK."}]}, delai=60)
        except (ErreurHTTP, OSError, ValueError) as autre:
            raise ErreurIA(_message_erreur_http(autre)) from autre
    except (OSError, ValueError) as erreur:
        raise ErreurIA(_message_erreur_http(erreur)) from erreur
    return f"ProfSuivi peut utiliser le modèle {reglages.modele} de ce service."
