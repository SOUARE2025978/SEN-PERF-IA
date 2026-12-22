@echo off
cd /d "%~dp0application"
if not exist ".venv\Scripts\python.exe" (
 echo Lancez OUVRIR.cmd une premiere fois pour installer SEN-PERF AI.
 pause
 exit /b 1
)
".venv\Scripts\python.exe" manage.py configurer_email
pause
