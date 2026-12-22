from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand
from plotly.offline.offline import get_plotlyjs

class Command(BaseCommand):
    help='Prépare les dépendances frontend locales nécessaires à SEN-PERF AI.'
    def handle(self,*args,**options):
        target=Path(settings.BASE_DIR)/'static'/'vendor'/'plotly.min.js'
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(get_plotlyjs(),encoding='utf-8')
        self.stdout.write(self.style.SUCCESS(f'Plotly local créé : {target}'))
