"""Test d’un appel d’outil sur une question fictive, puis mise à jour locale atomique."""
import getpass
import os
import re
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from services.analytics import agent


def save_config(key='', model=''):
    path=Path(settings.BASE_DIR)/'.env'
    source=path if path.exists() else path.with_name('.env.example')
    original=source.read_text(encoding='utf-8-sig')
    keep=[line for line in original.splitlines() if not re.match(
          r'^\s*(?:export\s+)?SENPERF_AGENT_(?:KEY|MODEL|ONLINE)\s*=',line)]
    keep += ['SENPERF_AGENT_ONLINE='+('1' if key else '0'),
             'SENPERF_AGENT_MODEL='+model,'SENPERF_AGENT_KEY='+key]
    tmp=tempfile.NamedTemporaryFile(mode='w',dir=path.parent,encoding='utf-8',delete=False)
    try:
        with tmp:
            tmp.write('\n'.join(keep)+'\n')
        os.replace(tmp.name,path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


class Command(BaseCommand):
    help='Active ou désactive l’agent connecté sans modifier les autres services.'

    def handle(self,*args,**options):
        self.stdout.write('1. Tester et activer Anthropic     2. Revenir au mode local et retirer la clé dédiée')
        choice=input('Votre choix (autre touche pour annuler) > ').strip()
        if choice=='2':
            save_config()
            self.stdout.write('Agent local activé. Les réglages des questions libres restent inchangés. Relancez OUVRIR.cmd.')
            return
        if choice!='1':
            return
        self.stdout.write('Avec l’accord de votre entreprise uniquement. Le mode connecté transmet la question et des indicateurs agrégés à Anthropic. Le test utilise des données fictives. Les appels API peuvent être facturés. La clé est enregistrée sur ce PC dans application/.env. Gardez ce fichier privé.')
        default=os.getenv('SENPERF_AGENT_MODEL') or os.getenv('ASSISTANT_MODEL') or 'claude-sonnet-4-6'
        model=input(f'Modèle [{default}] > ').strip() or default
        key=getpass.getpass('Clé API Anthropic (saisie masquée) > ').strip()
        if not re.fullmatch(r'[A-Za-z0-9._-]{1,150}',model) or not re.fullmatch(r'[A-Za-z0-9._-]{12,512}',key):
            raise CommandError('Format de clé ou de modèle incorrect. Configuration inchangée.')
        try:
            response=agent._request([dict(role='user',content='Test fictif. Appelez l’outil ventes.')],
                    [dict(name='ventes',description='Tester les ventes fictives',input_schema=dict(type='object',properties={}))],
                    key=key,model=model)
            if not any(x.get('type')=='tool_use' and x.get('name')=='ventes' for x in response):
                raise ValueError
        except HTTPError as exc:
            reason={401:'Clé refusée',403:'Accès refusé',404:'Modèle indisponible',429:'Quota ou débit dépassé'}.get(exc.code,'Vérifiez le modèle et les crédits API')
            raise CommandError(f'{reason} (HTTP {exc.code}). Configuration inchangée.') from None
        except (OSError,HTTPException,ValueError,KeyError,TypeError,AttributeError):
            raise CommandError('Test non concluant. Vérifiez Internet et le modèle. Configuration inchangée.') from None
        save_config(key,model)
        self.stdout.write(self.style.SUCCESS('Appel d’outil validé. Relancez OUVRIR.cmd puis ouvrez Assistant IA.'))
