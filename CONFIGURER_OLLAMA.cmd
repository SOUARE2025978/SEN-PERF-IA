@echo off
setlocal
cd /d "%~dp0application" || exit /b 1
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" configurer_ollama.py
) else (
    py -3.12 configurer_ollama.py
)
if errorlevel 1 echo Verifiez Python 3.12 et ouvrez Ollama sur votre PC.
pause
