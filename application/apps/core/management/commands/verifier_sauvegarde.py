"""Restauration de contrôle SQLite hors de la base active."""
import sqlite3
import tempfile
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError


def check_backup(path):
    with tempfile.TemporaryDirectory() as tmp:
        source=sqlite3.connect(Path(path).resolve().as_uri()+'?mode=ro',uri=True)
        restored=sqlite3.connect(str(Path(tmp)/'controle.sqlite3'))
        try:
            source.backup(restored)
            if restored.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or restored.execute('PRAGMA foreign_key_check').fetchone():
                raise CommandError('La copie restaurée contient des incohérences.')
            for table in ('django_migrations','auth_user','core_company','core_sale'):
                restored.execute('SELECT COUNT(*) FROM '+table).fetchone()
        finally:
            source.close()
            restored.close()


class Command(BaseCommand):
    def add_arguments(self,parser):
        parser.add_argument('fichier')
    def handle(self,*args,**options):
        try:
            check_backup(options['fichier'])
        except sqlite3.Error as exc:
            raise CommandError('Impossible de restaurer cette sauvegarde SQLite.') from exc
        self.stdout.write('Intégrité de la copie restaurée vérifiée. La base active est inchangée.')
