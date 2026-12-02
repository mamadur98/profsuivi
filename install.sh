#!/usr/bin/env bash
# ProfSuivi : installation ou mise à jour en une commande (macOS et Linux).
#
#   curl -fsSL https://raw.githubusercontent.com/COMPTE_GITHUB/profsuivi/main/install.sh | bash
#
# Relancer cette commande met ProfSuivi à jour : le code est remplacé, tes données
# (dossier ~/ProfSuivi-donnees) ne sont jamais touchées.

main() {
  set -euo pipefail
  local depot="${PROFSUIVI_DEPOT:-COMPTE_GITHUB/profsuivi}"
  local dossier="${PROFSUIVI_DOSSIER:-$HOME/ProfSuivi}"
  local donnees="$HOME/ProfSuivi-donnees"
  local marqueur=".profsuivi-installation"

  etape() { printf '\n\033[1m%s\033[0m\n' "$1"; }
  erreur() { printf '\n\033[31mProblème : %s\033[0m\n' "$1" >&2; exit 1; }

  case "$depot" in COMPTE_GITHUB/*) erreur "ce script n'est pas encore relié au dépôt GitHub de ProfSuivi.";; esac

  etape "1/6 · Vérification de ton ordinateur"
  case "$(uname -s)" in
    Darwin|Linux) ;;
    *) erreur "système non pris en charge. Sous Windows, utilise la commande PowerShell du fichier README.";;
  esac
  command -v curl >/dev/null 2>&1 || erreur "l'outil « curl » est nécessaire."
  command -v unzip >/dev/null 2>&1 || erreur "l'outil « unzip » est nécessaire."
  if [ -e "$dossier" ] && [ ! -f "$dossier/$marqueur" ] && [ -n "$(ls -A "$dossier" 2>/dev/null)" ]; then
    erreur "le dossier $dossier existe déjà et ne contient pas ProfSuivi. Renomme-le, puis relance la commande."
  fi
  echo "C'est bon."

  etape "2/6 · Installation de uv (il installe lui-même Python, sans droits administrateur)"
  export PATH="$HOME/.local/bin:$PATH"
  if command -v uv >/dev/null 2>&1; then
    echo "uv est déjà installé."
  else
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
    command -v uv >/dev/null 2>&1 || erreur "uv n'a pas pu être installé."
  fi

  etape "3/6 · Téléchargement de la dernière version de ProfSuivi"
  local travail infos archive version source
  travail="$(mktemp -d)"
  trap 'rm -rf "$travail"' EXIT
  infos="$(curl -fsSL -H "User-Agent: ProfSuivi" "https://api.github.com/repos/$depot/releases/latest")" || erreur "impossible de joindre GitHub (connexion Internet ?)."
  archive="$(printf '%s' "$infos" | grep -o '"zipball_url": *"[^"]*"' | head -1 | sed 's/.*"\(https[^"]*\)"$/\1/')"
  version="$(printf '%s' "$infos" | grep -o '"tag_name": *"[^"]*"' | head -1 | sed 's/.*"\([^"]*\)"$/\1/')"
  [ -n "$archive" ] || erreur "aucune version publiée n'a été trouvée."
  curl -fsSL "$archive" -o "$travail/profsuivi.zip" || erreur "le téléchargement a échoué."
  unzip -q "$travail/profsuivi.zip" -d "$travail/contenu"
  source="$(dirname "$(find "$travail/contenu" -maxdepth 2 -name pyproject.toml | head -1)")"
  [ -f "$source/pyproject.toml" ] || erreur "l'archive téléchargée ne contient pas ProfSuivi."
  mkdir -p "$dossier"
  if [ -f "$dossier/$marqueur" ]; then echo "ProfSuivi est déjà installé : mise à jour vers la version $version."; fi
  find "$dossier" -mindepth 1 -maxdepth 1 ! -name .venv ! -name "$marqueur" -exec rm -rf {} +
  cp -R "$source"/. "$dossier"/
  printf '{"depot": "%s", "version": "%s"}\n' "$depot" "$version" > "$dossier/$marqueur"
  chmod +x "$dossier/lancer.command" "$dossier/install.sh" "$dossier/uninstall.sh" 2>/dev/null || true
  echo "Version $version installée dans $dossier."

  etape "4/6 · Installation des composants (une minute environ)"
  (cd "$dossier" && uv sync --no-dev --quiet) || erreur "les composants n'ont pas pu être installés."

  etape "5/6 · Dossier de tes données"
  if [ -d "$donnees" ]; then
    echo "Tes données sont gardées telles quelles : $donnees"
  else
    mkdir -p "$donnees"
    echo "Dossier créé : $donnees"
  fi

  etape "6/6 · Raccourci sur le bureau"
  if [ "$(uname -s)" = "Darwin" ]; then
    local raccourci="$HOME/Desktop/ProfSuivi.command"
    printf '#!/bin/bash\nexec "%s/lancer.command"\n' "$dossier" > "$raccourci"
    chmod +x "$raccourci"
    echo "Raccourci créé : double-clique sur « ProfSuivi » sur ton bureau."
  else
    local lanceur="$HOME/.local/share/applications/profsuivi.desktop"
    mkdir -p "$(dirname "$lanceur")"
    printf '[Desktop Entry]\nType=Application\nName=ProfSuivi\nComment=Suivi pour enseignants\nExec=bash -c "cd \\"%s\\" && ./lancer.command"\nTerminal=true\n' "$dossier" > "$lanceur"
    [ -d "$HOME/Desktop" ] && cp "$lanceur" "$HOME/Desktop/ProfSuivi.desktop" && chmod +x "$HOME/Desktop/ProfSuivi.desktop"
    echo "Raccourci créé dans le menu des applications."
  fi

  printf '\n\033[1mProfSuivi est prêt.\033[0m Il s'"'"'ouvre dans ton navigateur ; laisse cette fenêtre ouverte pendant que tu l'"'"'utilises.\n'
  cd "$dossier" && exec uv run --quiet --no-dev python -m profsuivi
}

main "$@"
