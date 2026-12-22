from unittest.mock import patch
from urllib.parse import urlsplit
import re

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import IdentifiantConnexion


class RecuperationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('awa@example.org', email='awa@example.org', password='Ancien!432-A')
        self.user.last_login = timezone.now()
        self.user.save()
        IdentifiantConnexion.objects.create(user=self.user, valeur='awa.diop')

    def changer(self, lien):
        chemin = urlsplit(lien).path
        reponse = self.client.get(chemin, follow=True)
        self.assertContains(reponse, 'Enregistrer mon mot de passe')
        formulaire = reponse.request['PATH_INFO']
        mot = 'Fleuve!285-jardin'
        self.assertRedirects(self.client.post(formulaire, {'new_password1':mot,'new_password2':mot}),
                             reverse('password_reset_complete'))
        self.assertContains(self.client.get(chemin, follow=True), 'déjà servi')
        self.assertFalse(self.client.login(username=self.user.username, password='Ancien!432-A'))
        self.assertTrue(self.client.login(username=self.user.username, password=mot))

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend')
    def test_depuis_le_poste_local(self):
        self.assertNotContains(self.client.get(reverse('password_reset')), 'RECUPERER_MON_COMPTE.cmd')
        with patch('builtins.input', return_value='awa.diop'), patch('webbrowser.open',return_value=True) as navigateur:
            call_command('recuperer_compte')
        self.changer(navigateur.call_args.args[0])

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
    def test_email_et_identifiant(self):
        for valeur in ['inconnu','AWA@EXAMPLE.ORG','awa.diop']:
            self.assertRedirects(self.client.post(reverse('password_reset'),{'email':valeur}),
                                 reverse('password_reset_done'))
        self.assertEqual(len(mail.outbox),2)
        self.assertEqual(mail.outbox[-1].to, [self.user.email])
        self.changer(re.search(r'https?://\S+',mail.outbox[-1].body).group(0))

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend')
    def test_secours_en_ligne(self):
        from .secours import code_personnel
        code = code_personnel(self.user)
        url = reverse('password_reset')
        saisie = {'email': 'awa.diop', 'code': 'incorrect'}
        self.assertContains(self.client.post(url, saisie), 'Vérifiez votre identifiant')
        saisie['code'] = code
        reponse = self.client.post(url, saisie)
        self.assertEqual(reponse.status_code, 302)
        self.changer(reponse.url)
        self.client.logout()
        self.assertContains(self.client.post(url, saisie), 'Vérifiez votre identifiant')
