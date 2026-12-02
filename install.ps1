# ProfSuivi : installation ou mise à jour en une commande (Windows, PowerShell).
#
#   irm https://raw.githubusercontent.com/COMPTE_GITHUB/profsuivi/main/install.ps1 | iex
#
# Relancer cette commande met ProfSuivi à jour : le code est remplacé, tes données
# (dossier ProfSuivi-donnees de ton dossier personnel) ne sont jamais touchées.

& {
  $ErrorActionPreference = "Stop"
  $Depot = if ($env:PROFSUIVI_DEPOT) { $env:PROFSUIVI_DEPOT } else { "COMPTE_GITHUB/profsuivi" }
  $Dossier = if ($env:PROFSUIVI_DOSSIER) { $env:PROFSUIVI_DOSSIER } else { Join-Path $HOME "ProfSuivi" }
  $Donnees = Join-Path $HOME "ProfSuivi-donnees"
  $Marqueur = ".profsuivi-installation"

  function Etape($texte) { Write-Host ""; Write-Host $texte -ForegroundColor Cyan }
  function Erreur($texte) { Write-Host ""; Write-Host "Problème : $texte" -ForegroundColor Red; throw $texte }

  if ($Depot -like "COMPTE_GITHUB/*") { Erreur "ce script n'est pas encore relié au dépôt GitHub de ProfSuivi." }

  Etape "1/6 · Vérification de ton ordinateur"
  if ((Test-Path $Dossier) -and -not (Test-Path (Join-Path $Dossier $Marqueur)) -and (Get-ChildItem $Dossier -Force | Select-Object -First 1)) {
    Erreur "le dossier $Dossier existe déjà et ne contient pas ProfSuivi. Renomme-le, puis relance la commande."
  }
  Write-Host "C'est bon."

  Etape "2/6 · Installation de uv (il installe lui-même Python, sans droits administrateur)"
  $env:Path = "$HOME\.local\bin;$env:Path"
  if (Get-Command uv -ErrorAction SilentlyContinue) {
    Write-Host "uv est déjà installé."
  } else {
    powershell -ExecutionPolicy ByPass -NoProfile -Command "irm https://astral.sh/uv/install.ps1 | iex"
    $env:Path = "$HOME\.local\bin;$env:Path"
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { Erreur "uv n'a pas pu être installé." }
  }

  Etape "3/6 · Téléchargement de la dernière version de ProfSuivi"
  $Travail = Join-Path ([System.IO.Path]::GetTempPath()) ("profsuivi-" + [guid]::NewGuid())
  New-Item -ItemType Directory -Path $Travail | Out-Null
  try {
    try {
      $Infos = Invoke-RestMethod "https://api.github.com/repos/$Depot/releases/latest" -Headers @{ "User-Agent" = "ProfSuivi" }
    } catch { Erreur "impossible de joindre GitHub (connexion Internet ?)." }
    if (-not $Infos.zipball_url) { Erreur "aucune version publiée n'a été trouvée." }
    $Version = $Infos.tag_name
    $Zip = Join-Path $Travail "profsuivi.zip"
    Invoke-WebRequest $Infos.zipball_url -OutFile $Zip -Headers @{ "User-Agent" = "ProfSuivi" } -UseBasicParsing
    Expand-Archive $Zip -DestinationPath (Join-Path $Travail "contenu")
    $Projet = Get-ChildItem (Join-Path $Travail "contenu") -Recurse -Depth 2 -Filter pyproject.toml | Select-Object -First 1
    if (-not $Projet) { Erreur "l'archive téléchargée ne contient pas ProfSuivi." }
    New-Item -ItemType Directory -Force -Path $Dossier | Out-Null
    if (Test-Path (Join-Path $Dossier $Marqueur)) { Write-Host "ProfSuivi est déjà installé : mise à jour vers la version $Version." }
    Get-ChildItem $Dossier -Force | Where-Object { $_.Name -notin @(".venv", $Marqueur) } | Remove-Item -Recurse -Force
    Copy-Item (Join-Path $Projet.Directory.FullName "*") $Dossier -Recurse -Force
    Set-Content -Path (Join-Path $Dossier $Marqueur) -Value ("{""depot"": ""$Depot"", ""version"": ""$Version""}") -Encoding UTF8
    Write-Host "Version $Version installée dans $Dossier."
  } finally {
    Remove-Item $Travail -Recurse -Force -ErrorAction SilentlyContinue
  }

  Etape "4/6 · Installation des composants (une minute environ)"
  Push-Location $Dossier
  try { uv sync --no-dev --quiet; if ($LASTEXITCODE -ne 0) { Erreur "les composants n'ont pas pu être installés." } } finally { Pop-Location }

  Etape "5/6 · Dossier de tes données"
  if (Test-Path $Donnees) { Write-Host "Tes données sont gardées telles quelles : $Donnees" }
  else { New-Item -ItemType Directory -Path $Donnees | Out-Null; Write-Host "Dossier créé : $Donnees" }

  Etape "6/6 · Raccourcis sur le bureau et dans le menu Démarrer"
  $Shell = New-Object -ComObject WScript.Shell
  foreach ($Lieu in @([Environment]::GetFolderPath("Desktop"), [Environment]::GetFolderPath("Programs"))) {
    $Raccourci = $Shell.CreateShortcut((Join-Path $Lieu "ProfSuivi.lnk"))
    $Raccourci.TargetPath = Join-Path $Dossier "lancer.bat"
    $Raccourci.WorkingDirectory = $Dossier
    $Raccourci.Description = "ProfSuivi : suivi pour enseignants"
    $Raccourci.Save()
  }
  Write-Host "Raccourcis créés : « ProfSuivi » sur le bureau et dans le menu Démarrer."

  Write-Host ""
  Write-Host "ProfSuivi est prêt. Il s'ouvre dans ton navigateur ; laisse la fenêtre noire ouverte pendant que tu l'utilises." -ForegroundColor Green
  Start-Process (Join-Path $Dossier "lancer.bat") -WorkingDirectory $Dossier
}
