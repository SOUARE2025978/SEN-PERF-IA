from datetime import timedelta
from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from .models import Company, Membership, Sale


class PilotagePersonnelTests(TestCase):
    def setUp(self):
        cache.clear()
        self.company = Company.objects.create(name='Entreprise personnelle')
        self.user = User.objects.create_user('PROFIL_TEST')
        Membership.objects.create(user=self.user, company=self.company, role='admin')
        self.client.force_login(self.user)
        self.today = timezone.localdate()

    def test_periodes_journal_et_export(self):
        other = Company.objects.create(name='Autre entreprise')
        for company, offset, reference, total in [
            (self.company, 0, 'RECENTE', 1200), (self.company, 20, 'ANCIENNE', 5500),
            (other, 0, 'CONFIDENTIEL', 90000)]:
            Sale.objects.create(company=company, reference=reference, total=total,
                                date=self.today-timedelta(days=offset))
        for days, expected in [(7, 1200), (30, 6700), (90, 6700)]:
            resp = self.client.get(reverse('dashboard'), {'jours': days})
            self.assertEqual(resp.context['selected']['revenue'], expected)
            self.assertNotContains(resp, 'CONFIDENTIEL')
            out = self.client.get(reverse('dashboard_export', args=['json']), {'jours': days}).json()
            self.assertEqual(out['indicateurs'][0][1], expected)
            self.assertEqual(out['periode'], f'{self.today-timedelta(days=days-1)} au {self.today}')

    def test_etat_vide_et_question_assistant(self):
        resp = self.client.get(reverse('dashboard'), {'jours': 'incorrect'})
        self.assertContains(resp, 'Aucune vente terminée enregistrée sur ces 30 jours')
        self.assertNotContains(resp, 'id="revenueChart"')
        assistant = self.client.get(reverse('assistant'), {'jours': '7'})
        self.assertContains(assistant, 'sur les 7 derniers jours')
        self.assertNotContains(resp, 'Inviter un membre')

    def test_connexion_personnelle(self):
        self.client.logout()
        resp = self.client.get(reverse('login'))
        self.assertNotContains(resp, 'Retrouvez les ventes, les stocks et les priorités de votre entreprise.')
        self.assertContains(resp, 'S’inscrire')
        self.assertContains(resp, 'Se connecter')
        for absent in ('Espace personnel', 'Votre tableau de bord', 'Créer un compte', 'Me connecter'):
            self.assertNotContains(resp, absent)
        self.assertNotContains(resp, 'value="PROFIL_TEST"')
