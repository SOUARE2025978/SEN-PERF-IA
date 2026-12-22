"""Vérifie la configuration e-mail : python manage.py tester_email adresse@exemple.com"""
from django.conf import settings
from django.core.mail import send_mail
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Envoie un e-mail de test avec la configuration actuelle et affiche la cause en cas d’échec.'

    def add_arguments(self, parser):
        parser.add_argument('destinataire')

    def handle(self, *args, **options):
        self.stdout.write(f'Mode d’envoi : {settings.EMAIL_BACKEND}')
        if settings.EMAIL_BACKEND.endswith('console.EmailBackend'):
            raise CommandError(
                'Aucun envoi réel : renseignez EMAIL_HOST_USER et EMAIL_HOST_PASSWORD dans le fichier .env, puis relancez.')
        else:
            self.stdout.write(f'Serveur : {settings.EMAIL_HOST}:{settings.EMAIL_PORT} (TLS={settings.EMAIL_USE_TLS}), '
                              f'expéditeur : {settings.DEFAULT_FROM_EMAIL}')
        try:
            accepted = send_mail('Test SEN-PERF AI', 'Si vous lisez ce message, l’envoi d’e-mails fonctionne.', None, [options['destinataire']])
            if accepted != 1: raise CommandError('Message non accepté.')
        except Exception as exc:
            raise CommandError(f'Échec de l’envoi : {exc}')
        self.stdout.write(self.style.SUCCESS('Message remis au serveur d’e-mail. Vérifiez la boîte de réception et les courriers indésirables.'))
