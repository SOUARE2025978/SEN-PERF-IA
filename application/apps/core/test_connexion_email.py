from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase
from django.urls import reverse


class ParcoursConnexionTests(TestCase):
    def test_compte_personnel(self):
        user = User.objects.create_user('PROFIL_TEST', password='Essai-local!908')
        url = reverse('login')
        self.assertContains(self.client.get(url), 'Identifiant ou adresse e-mail')
        self.client.post(url, {'username': 'PROFIL_TEST', 'password': 'Essai-local!908'})
        self.assertEqual(self.client.session['_auth_user_id'], str(user.pk))

    def test_reconnexion_apres_inscription(self):
        password = 'Essai-local!908'
        adresse = 'Awa.Fall@Example.org'
        self.assertRedirects(self.client.post(reverse('register'), {
            'first_name': 'Awa', 'last_name': 'Fall', 'email': adresse,
            'password1': password, 'password2': password,
        }), reverse('choisir_identifiant'))
        self.assertFalse(User.objects.filter(email=adresse.lower()).exists())
        response = self.client.post(reverse('choisir_identifiant'), {'identifiant':'awa.fall'})
        self.assertRedirects(response, reverse('login'))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Votre compte a été créé', mail.outbox[0].body)
        self.client.logout()
        self.client.post(reverse('login'), {'username':'awa.fall', 'password':password})
        self.assertIn('_auth_user_id', self.client.session)
        self.client.logout()
        self.client.post(reverse('login'), {'username': adresse, 'password': password})
        utilisateur = User.objects.get(username=adresse.lower())
        self.assertEqual(self.client.session['_auth_user_id'], str(utilisateur.pk))
