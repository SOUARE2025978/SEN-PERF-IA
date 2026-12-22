from threading import Thread, Event
from .traiter_confirmations import surveiller
from webbrowser import open_new_tab

from django.contrib.staticfiles.management.commands.runserver import Command as StaticServer


class Command(StaticServer):
    help = 'Démarre le serveur local et ouvre la connexion lorsque le port est prêt.'

    def on_bind(self, server_port):
        super().on_bind(server_port)
        Thread(target=surveiller, args=(Event(),), daemon=True).start()
        Thread(target=daily_backup,daemon=True).start()
        address = f'{self.protocol}://127.0.0.1:{server_port}/connexion/'
        Thread(target=open_new_tab, args=(address,), daemon=True).start()


def daily_backup():
    from datetime import date
    import logging
    from django.conf import settings
    from django.core.management import call_command
    if settings.DATABASES['default']['ENGINE']!='django.db.backends.sqlite3':
        return
    wait=Event()
    last=date.today()
    while not wait.wait(3600):
        if date.today()!=last:
            try:
                call_command('sauvegarder')
                last=date.today()
            except Exception:
                logging.getLogger(__name__).exception('Sauvegarde quotidienne impossible')
