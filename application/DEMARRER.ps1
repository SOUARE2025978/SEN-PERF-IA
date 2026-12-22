$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
function Check-Exit { if ($LASTEXITCODE -ne 0) { throw 'La commande a echoue. Consultez le message ci-dessus.' } }
try {
    if (Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue) {
        throw "Le port 8000 est deja utilise. Si une ancienne version est ouverte, arretez-la avec Ctrl+C dans sa fenetre, puis relancez OUVRIR.cmd."
    }
    Write-Host 'SEN-PERF AI - Tableau de bord' -ForegroundColor Green
    if (-not (Test-Path -LiteralPath '.venv\Scripts\python.exe')) {
        Write-Host 'Creation de votre environnement Python 3.12...'
        & py -3.12 -m venv .venv
        Check-Exit
    }
    $python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    & $python -I verifier_pip.py
    Check-Exit
    & $python -c "import importlib.util,sys; sys.exit(0 if all(importlib.util.find_spec(m) for m in ('django','rest_framework','pandas','numpy','sklearn','reportlab','plotly','odf','xlrd','defusedxml','openpyxl','PIL','dotenv','whitenoise','joblib')) else 1)"
    if ($LASTEXITCODE -ne 0 -or (Test-Path -LiteralPath '.installer_dependances')) {
        Write-Host 'Installation des dependances...'
        & $python -m pip install -r requirements.txt
        Check-Exit
        Remove-Item -LiteralPath '.installer_dependances' -ErrorAction SilentlyContinue
    }
    if (-not (Test-Path -LiteralPath '.env')) { Copy-Item -LiteralPath '.env.example' -Destination '.env' }
    & $python nettoyage_version.py
    Check-Exit
    & $python manage.py check
    Check-Exit
    # Cette commande lit DATABASE_NAME et la configuration Django existante.
    & $python -c "import os; os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); import django; django.setup(); from django.conf import settings; from pathlib import Path; from django.core.management import call_command; c=settings.DATABASES['default']; call_command('sauvegarder') if c['ENGINE']=='django.db.backends.sqlite3' and Path(c['NAME']).is_file() else None"
    Check-Exit
    & $python manage.py migrate
    Check-Exit
    & $python -c "import os;os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings');from django.conf import settings;print('Courriel : configurez le compte expediteur avec CONFIGURER_EMAIL.cmd puis relancez. Les confirmations en attente seront reprises.') if settings.EMAIL_BACKEND.endswith('console.EmailBackend') else None"
    Write-Host 'Application : http://127.0.0.1:8000/ - Gardez cette fenetre ouverte.'
    & $python manage.py ouvrir_local 127.0.0.1:8000 --noreload
    Check-Exit
} catch {
    Write-Host $_.Exception.Message -ForegroundColor Red
    Read-Host 'Appuyez sur Entree pour fermer'
    exit 1
}
