@echo off
rem ProfSuivi : lanceur Windows. Double-clique sur ce fichier pour ouvrir l'application.
chcp 65001 >nul
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%PATH%"

where uv >nul 2>nul || goto :sans_uv

if not exist ".venv" echo Première ouverture : installation des composants, environ une minute...

uv run --quiet --no-dev python -m profsuivi %*
set "code=%errorlevel%"
if not "%code%"=="0" (
  echo.
  echo ProfSuivi s'est arrêté à cause d'une erreur, voir ci-dessus.
  pause
)
exit /b %code%

:sans_uv
echo ProfSuivi a besoin de l'outil "uv", qui n'est pas installé sur cet ordinateur.
echo Relance la commande d'installation de ProfSuivi, voir le fichier README.md.
pause
exit /b 1
