@echo off
setlocal
cd /d "%~dp0application" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
  echo Lancez une premiere fois le programme SEN-PERF puis fermez-le avant cette installation.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install -r previsions-avancees.txt
if errorlevel 1 (
  echo Installation incomplete. Verifiez la connexion Internet.
) else (
  echo Relancez le programme et choisissez une periode de 90 jours ou plus.
)
pause
