"""Protections propres à une application web locale.

ProfSuivi n'écoute que sur 127.0.0.1. Mais un site web ouvert dans le même navigateur
pourrait essayer d'envoyer des requêtes à http://localhost:8000. Ce middleware refuse :
- les requêtes dont l'en-tête Host n'est pas localhost ou 127.0.0.1 (attaque par
  « DNS rebinding ») ;
- les requêtes qui modifient des données (POST…) quand elles viennent d'un autre site.
"""

from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

HOTES_AUTORISES = frozenset({"localhost", "127.0.0.1"})
METHODES_SANS_EFFET = frozenset({"GET", "HEAD", "OPTIONS"})


def _nom_hote(valeur: str) -> str:
    try:
        return (urlsplit(f"//{valeur}").hostname or "").lower()
    except ValueError:
        return ""


def refus(scope: Scope) -> Response | None:
    en_tetes = Headers(scope=scope)
    hote = en_tetes.get("host", "")
    if _nom_hote(hote) not in HOTES_AUTORISES:
        return PlainTextResponse(
            "Adresse non autorisée. Ouvre ProfSuivi à l'adresse http://localhost.", status_code=400
        )
    if scope["method"] in METHODES_SANS_EFFET:
        return None
    site = en_tetes.get("sec-fetch-site")
    origine = en_tetes.get("origin")
    if (site is not None and site not in ("same-origin", "none")) or (
        origine is not None and origine != f"http://{hote}"
    ):
        return PlainTextResponse("Requête refusée : elle ne vient pas de ProfSuivi.", status_code=403)
    return None


class ProtectionLocale:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            reponse = refus(scope)
            if reponse is not None:
                await reponse(scope, receive, send)
                return
        await self.app(scope, receive, send)
