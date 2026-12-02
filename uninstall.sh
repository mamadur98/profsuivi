#!/usr/bin/env bash
# ProfSuivi : désinstallation (macOS et Linux). Supprime le code et le raccourci ;
# demande avant de toucher à tes données, et propose d'en faire une copie d'abord.
#
#   bash ~/ProfSuivi/uninstall.sh

main() {
  set -euo pipefail
  local dossier="${PROFSUIVI_DOSSIER:-$HOME/ProfSuivi}"
  local donnees="$HOME/ProfSuivi-donnees"
  local reponse

  demander() { printf '%s [o/N] ' "$1"; read -r reponse </dev/tty || reponse=""; case "$reponse" in o|O|oui|Oui) return 0;; *) return 1;; esac; }

  echo "Désinstallation de ProfSuivi"
  if [ ! -f "$dossier/.profsuivi-installation" ]; then
    echo "ProfSuivi n'est pas installé dans $dossier : rien à supprimer."
  elif demander "Supprimer l'application (dossier $dossier) ?"; then
    rm -rf "$dossier"
    rm -f "$HOME/Desktop/ProfSuivi.command" "$HOME/Desktop/ProfSuivi.desktop" "$HOME/.local/share/applications/profsuivi.desktop"
    echo "Application supprimée."
  fi

  if [ -d "$donnees" ]; then
    echo
    echo "Tes données (cours, suivi, cahier de textes…) sont dans $donnees."
    if demander "Veux-tu aussi supprimer tes données ?"; then
      if demander "Faire d'abord une copie de tes données sur le bureau ?"; then
        local copie="$HOME/Desktop/ProfSuivi-donnees-$(date +%Y-%m-%d).zip"
        (cd "$(dirname "$donnees")" && zip -qr "$copie" "$(basename "$donnees")" -x "*/.env")
        echo "Copie faite : $copie"
      fi
      rm -rf "$donnees"
      echo "Données supprimées."
    else
      echo "Tes données sont gardées."
    fi
  fi
  echo "Terminé."
}

main "$@"
