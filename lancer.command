#!/bin/bash
# ProfSuivi : lanceur macOS. Double-clique sur ce fichier pour ouvrir l'application.

cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

if ! command -v uv >/dev/null 2>&1; then
  echo "ProfSuivi a besoin de l'outil « uv », qui n'est pas installé sur cet ordinateur."
  echo "Relance la commande d'installation de ProfSuivi (voir le fichier README.md)."
  read -r -p "Appuie sur Entrée pour fermer cette fenêtre."
  exit 1
fi

if [ ! -d ".venv" ]; then
  echo "Première ouverture : installation des composants (environ une minute)…"
fi

uv run --quiet --no-dev python -m profsuivi "$@"
code=$?
if [ "$code" -ne 0 ] && [ "$code" -ne 130 ]; then
  echo
  read -r -p "ProfSuivi s'est arrêté à cause d'une erreur (voir ci-dessus). Appuie sur Entrée pour fermer cette fenêtre."
fi
exit "$code"
