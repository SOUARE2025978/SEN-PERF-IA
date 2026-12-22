from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Company, Membership


class AssistantPageEtWidgetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('profil-test', password='MotDePasse-Solide-42', first_name='Utilisateur')
        self.co = Company.objects.create(name='Chat SARL')
        Membership.objects.create(user=self.user, company=self.co, role='admin')
        self.client.force_login(self.user)

    def test_page_personnalisee_sans_suggestions(self):
        page = self.client.get(reverse('assistant'))
        self.assertContains(page, 'Utilisateur, que souhaitez-vous comprendre ?')
        for absent in ('suggestion-grid', 'data-ask', 'Comment poser une question', 'Comment évolue mon chiffre'):
            self.assertNotContains(page, absent)
        self.assertContains(page, 'data-ia-page')
        self.assertContains(page, 'data-ia-input')
        self.assertContains(page, reverse('assistant_inline'))
        self.assertNotContains(page, 'data-ia-widget')  # pas de doublon avec le chatbot flottant

    def test_chatbot_flottant_sur_les_autres_pages_et_meme_endpoint(self):
        for nom in ('dashboard', 'diagnostic', 'finance'):
            page = self.client.get(reverse(nom))
            self.assertContains(page, 'data-ia-widget', msg_prefix=nom)
            self.assertContains(page, reverse('assistant_inline'), msg_prefix=nom)
        self.assertNotContains(self.client.get(reverse('dashboard')), 'studio-assistant')

    def test_nom_absent_pas_de_virgule_orpheline(self):
        self.user.first_name = ''; self.user.save()
        page = self.client.get(reverse('assistant'))
        self.assertContains(page, '<h1>Que souhaitez-vous comprendre ?</h1>')

    def test_endpoint_partage(self):
        r = self.client.post(reverse('assistant_inline'), {'question': 'Mon chiffre d’affaires ce mois-ci ?'})
        self.assertEqual(r.status_code, 200)
        self.assertIn('answer', r.json())
