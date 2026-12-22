from pathlib import Path
from datetime import datetime
import sqlite3
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

class Command(BaseCommand):
    help='Créer une sauvegarde cohérente de la base SQLite locale.'
    def handle(self,*args,**options):
        config=settings.DATABASES['default']
        if config['ENGINE']!='django.db.backends.sqlite3':raise CommandError('Pour PostgreSQL, utilisez pg_dump avec vos paramètres de connexion.')
        source=Path(config['NAME'])
        if not source.is_file():raise CommandError('Base locale introuvable.')
        folder=settings.BASE_DIR/'sauvegardes';folder.mkdir(exist_ok=True)
        target=folder/('senperf_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.sqlite3')
        with sqlite3.connect(source) as src,sqlite3.connect(target) as dst:
            src.backup(dst)
        from .verifier_sauvegarde import check_backup
        check_backup(target)
        self.stdout.write(self.style.SUCCESS('Sauvegarde créée : '+str(target)))
