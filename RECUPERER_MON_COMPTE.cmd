@echo off
cd /d "%~dp0application"
if not exist ".venv\Scripts\python.exe" (
 echo Lancez OUVRIR.cmd puis revenez ici.
 pause
 exit /b 1
)
echo Gardez OUVRIR.cmd ouvert pendant la recuperation.
".venv\Scripts\python.exe" manage.py recuperer_compte
pause
