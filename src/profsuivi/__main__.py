"""Point d'entrée : `python -m profsuivi` (ou la commande `profsuivi`).

Démarre le serveur local et ouvre le navigateur. Si ProfSuivi tourne déjà,
ouvre seulement le navigateur.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from . import NOM_APPLICATION, __version__
from .app import creer_application
from .config import PORT_PAR_DEFAUT, DossierDonneesInvalide
from .db import ErreurBase

HOTE = "127.0.0.1"  # uniquement cet ordinateur : l'appli n'est pas visible sur le réseau


def etat_du_port(port: int) -> str:
    """« libre », « profsuivi » (ProfSuivi y tourne déjà) ou « occupe » (un autre programme)."""
    try:
        with socket.create_connection((HOTE, port), timeout=0.5):
            pass
    except OSError:
        return "libre"
    ouvreur = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with ouvreur.open(f"http://{HOTE}:{port}/sante", timeout=2) as reponse:
            infos = json.load(reponse)
    except (OSError, ValueError):
        return "occupe"
    if isinstance(infos, dict) and infos.get("application") == NOM_APPLICATION:
        return "profsuivi"
    return "occupe"


def _ouvrir_navigateur_quand_pret(url: str, port: int, delai: float = 30.0) -> None:
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if etat_du_port(port) == "profsuivi":
            webbrowser.open(url)
            return
        time.sleep(0.3)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="profsuivi", description="Lance ProfSuivi sur cet ordinateur.")
    parser.add_argument("--port", type=int, default=PORT_PAR_DEFAUT, help=f"port local (par défaut {PORT_PAR_DEFAUT})")
    parser.add_argument(
        "--donnees",
        type=Path,
        default=None,
        help="dossier de données (par défaut ~/ProfSuivi-donnees, ou la variable PROFSUIVI_DONNEES)",
    )
    parser.add_argument("--sans-navigateur", action="store_true", help="ne pas ouvrir le navigateur")
    args = parser.parse_args(argv)
    url = f"http://localhost:{args.port}"

    etat = etat_du_port(args.port)
    if etat == "profsuivi":
        print(f"{NOM_APPLICATION} est déjà ouvert : {url}")
        if not args.sans_navigateur:
            webbrowser.open(url)
        return 0
    if etat == "occupe":
        print(
            f"Le port {args.port} est déjà utilisé par un autre programme.\n"
            f"Ferme ce programme, ou lance ProfSuivi sur un autre port : "
            f"python -m profsuivi --port {args.port + 1}",
            file=sys.stderr,
        )
        return 1

    try:
        app = creer_application(args.donnees)
    except (DossierDonneesInvalide, ErreurBase) as erreur:
        print(f"{NOM_APPLICATION} ne peut pas démarrer : {erreur}", file=sys.stderr)
        return 1

    print(
        f"{NOM_APPLICATION} {__version__}\n"
        f"  Adresse : {url}\n"
        f"  Données : {app.state.emplacements.racine}\n"
        "Laisse cette fenêtre ouverte pendant que tu utilises ProfSuivi.\n"
        "Pour l'arrêter, ferme-la (ou appuie sur Ctrl+C).",
        flush=True,
    )
    if not args.sans_navigateur:
        threading.Thread(target=_ouvrir_navigateur_quand_pret, args=(url, args.port), daemon=True).start()
    uvicorn.run(app, host=HOTE, port=args.port, log_level="warning", access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
