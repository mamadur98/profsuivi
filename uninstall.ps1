# ProfSuivi : désinstallation (Windows). Supprime le code et les raccourcis ;
# demande avant de toucher à tes données, et propose d'en faire une copie d'abord.
#
#   powershell -ExecutionPolicy ByPass -File "$HOME\ProfSuivi\uninstall.ps1"

& {
  $Dossier = if ($env:PROFSUIVI_DOSSIER) { $env:PROFSUIVI_DOSSIER } else { Join-Path $HOME "ProfSuivi" }
  $Donnees = Join-Path $HOME "ProfSuivi-donnees"
  function Demander($question) { (Read-Host "$question [o/N]") -match "^(o|oui)$" }

  Write-Host "Désinstallation de ProfSuivi"
  if (-not (Test-Path (Join-Path $Dossier ".profsuivi-installation"))) {
    Write-Host "ProfSuivi n'est pas installé dans $Dossier : rien à supprimer."
  } elseif (Demander "Supprimer l'application (dossier $Dossier) ?") {
    Set-Location $HOME
    Remove-Item $Dossier -Recurse -Force
    foreach ($Lieu in @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))) {
      Remove-Item (Join-Path $Lieu "ProfSuivi.lnk") -ErrorAction SilentlyContinue
    }
    Write-Host "Application supprimée."
  }

  if (Test-Path $Donnees) {
    Write-Host ""
    Write-Host "Tes données (cours, suivi, cahier de textes…) sont dans $Donnees."
    if (Demander "Veux-tu aussi supprimer tes données ?") {
      if (Demander "Faire d'abord une copie de tes données sur le bureau ?") {
        $Copie = Join-Path ([Environment]::GetFolderPath("Desktop")) ("ProfSuivi-donnees-" + (Get-Date -Format "yyyy-MM-dd") + ".zip")
        Get-ChildItem $Donnees -Force | Where-Object { $_.Name -ne ".env" } | Compress-Archive -DestinationPath $Copie -Force
        Write-Host "Copie faite : $Copie"
      }
      Remove-Item $Donnees -Recurse -Force
      Write-Host "Données supprimées."
    } else {
      Write-Host "Tes données sont gardées."
    }
  }
  Write-Host "Terminé."
}
