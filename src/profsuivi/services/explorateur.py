"""Ouverture d'un dossier dans le gestionnaire de fichiers de l'ordinateur."""

import os
import subprocess
import sys
from pathlib import Path


def ouvrir_dans_explorateur(chemin: Path) -> None:
    """Ouvre le dossier dans le Finder (macOS), l'Explorateur (Windows) ou équivalent (Linux)."""
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", str(chemin)])
        elif sys.platform == "win32":
            os.startfile(chemin)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(chemin)])
    except OSError:
        pass  # pas de gestionnaire de fichiers disponible : le chemin reste affiché à l'écran
