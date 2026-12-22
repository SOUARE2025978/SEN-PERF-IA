import logging
from threading import Event

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from apps.core.inscription import traiter_confirmations


def surveiller(arret):
    while not arret.is_set():
        close_old_connections()
        try:
            traiter_confirmations()
        except Exception:
            logging.getLogger(__name__).exception('Traitement des confirmations interrompu')
        finally:
            close_old_connections()
        arret.wait(30)


class Command(BaseCommand):
    help = 'Expédie les confirmations en attente. --continu active la reprise automatique.'

    def add_arguments(self, parser):
        parser.add_argument('--continu', action='store_true')

    def handle(self, *args, **options):
        if options['continu']:
            surveiller(Event())
        else:
            traiter_confirmations()
