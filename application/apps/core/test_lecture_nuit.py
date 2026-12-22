from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Company, Membership


class LectureTests(TestCase):
    def setUp(self):
        user = User.objects.create_user('lecteur')
        company = Company.objects.create(name='Entreprise de vérification')
        Membership.objects.create(user=user, company=company, role='admin')
        self.client.force_login(user)

    def test_journal_vide_et_recherche(self):
        url = reverse('sales_ledger')
        response = self.client.get(url)
        self.assertContains(response, 'Aucune vente enregistrée')
        self.assertNotContains(response, 'Pages de ventes')
        response = self.client.get(url, {'q': 'inconnue'})
        self.assertContains(response, 'Effacer la recherche')
        self.assertNotContains(response, 'Votre première transaction')
