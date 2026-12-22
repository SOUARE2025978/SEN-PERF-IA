import webbrowser

from django.contrib.auth.tokens import default_token_generator
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from apps.core.recuperation import compte_recuperable


class Command(BaseCommand):
    help = 'Ouvre la récupération de compte depuis le poste qui héberge SEN-PERF AI.'

    def handle(self, *args, **options):
        identifiant = input('Votre identifiant ou adresse e-mail : ').strip()
        compte = compte_recuperable(identifiant)
        if compte is None:
            raise CommandError('Aucun compte actif déjà utilisé ne correspond à cette saisie.')
        chemin = reverse('password_reset_confirm', kwargs={
            'uidb64': urlsafe_base64_encode(force_bytes(compte.pk)),
            'token': default_token_generator.make_token(compte),
        })
        lien = 'http://127.0.0.1:8000' + chemin
        if not webbrowser.open(lien):
            self.stdout.write('Ouvrez ce lien dans votre navigateur : ' + lien)
