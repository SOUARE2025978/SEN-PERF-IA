from datetime import timedelta
from django.contrib.auth.models import User
from django.test import TestCase
from django.utils import timezone
from django.core.cache import cache
from .models import Company, Membership, Sale

class PilotagePeriodeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.company = Company.objects.create(name='Organisation test')
        user = User.objects.create_user('PROFIL_TEST')
        Membership.objects.create(company=self.company, user=user, role='admin')
        self.client.force_login(user)

    def test_journal_vide(self):
        page = self.client.get('/dashboard/')
        self.assertContains(page, 'Importer mes premières ventes')
        self.assertContains(page, 'Aucune vente terminée enregistrée sur ces 30 jours.')
        self.assertNotContains(page, 'Analyser mes ventes')

    def test_vente_hors_periode_et_sur_periode(self):
        Sale.objects.create(company=self.company, date=timezone.localdate()-timedelta(days=12),
                            reference='V-1', total=15000, cost_total=8000)
        courte = self.client.get('/dashboard/?jours=7')
        self.assertContains(courte, 'Vérifier les ventes enregistrées')
        self.assertNotContains(courte, 'Importer mes premières ventes')
        longue = self.client.get('/dashboard/?jours=30')
        self.assertContains(longue, 'Analyser mes ventes')
        self.assertContains(longue, '15.000 F CFA')
        self.assertNotContains(longue, 'Aucune vente terminée enregistrée sur ces 30 jours.')
