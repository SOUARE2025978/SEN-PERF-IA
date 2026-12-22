from datetime import date, timedelta

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from services.analytics.alerts import sync_alerts

from .models import Alert, Company, Customer, Membership, Product, Sale, SaleLine, Stock


class AlertesIntelligentesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user('gerante', password='MotDePasse-Solide-42')
        self.co = Company.objects.create(name='Alertes SARL')
        Membership.objects.create(user=self.user, company=self.co, role='admin')
        self.p = Product.objects.create(company=self.co, sku='P1', name='Riz brisé', sale_price=500, cost_price=300)
        self.stock = Stock.objects.create(company=self.co, product=self.p, quantity=0, min_quantity=5)
        self.today = timezone.localdate()
        s = Sale.objects.create(company=self.co, reference='V1', date=self.today - timedelta(days=2), total=1000, cost_total=600)
        SaleLine.objects.create(sale=s, product=self.p, quantity=2, unit_price=500, unit_cost=300)
        self.client.force_login(self.user)

    def test_rupture_detectee_sans_doublon(self):
        sync_alerts(self.co); sync_alerts(self.co)
        actives = self.co.alerts.filter(resolved=False, code='stock_rupture')
        self.assertEqual(actives.count(), 1)
        a = actives.get()
        self.assertEqual(a.severity, 'critical')
        self.assertIn('Riz brisé', a.problem)
        self.assertTrue(a.action)

    def test_lire_une_alerte_ne_la_resout_pas(self):
        sync_alerts(self.co)
        a = self.co.alerts.get(code='stock_rupture')
        self.client.post(reverse('resolve_alert', args=[a.pk]))
        a.refresh_from_db(); self.assertTrue(a.is_read); self.assertFalse(a.resolved)
        sync_alerts(self.co)
        a.refresh_from_db(); self.assertFalse(a.resolved)

    def test_resolution_automatique_puis_reactivation(self):
        sync_alerts(self.co)
        self.stock.quantity = 500; self.stock.save()
        sync_alerts(self.co)
        a = self.co.alerts.get(code='stock_rupture'); self.assertTrue(a.resolved)
        self.assertFalse(self.co.alerts.filter(resolved=False, code__in=['stock_rupture', 'stock_risque']).exists())
        self.stock.quantity = 0; self.stock.save()
        sync_alerts(self.co)
        self.assertEqual(self.co.alerts.filter(code='stock_rupture').count(), 1)
        a.refresh_from_db(); self.assertFalse(a.resolved); self.assertFalse(a.is_read)

    def test_anciennes_alertes_sans_code_sont_resolues(self):
        Alert.objects.create(company=self.co, title='Alerte fictive', problem='x')
        sync_alerts(self.co)
        self.assertTrue(self.co.alerts.get(title='Alerte fictive').resolved)

    def test_page_sans_alerte(self):
        co = Company.objects.create(name='Vide')
        user = User.objects.create_user('vide', password='MotDePasse-Solide-42')
        Membership.objects.create(user=user, company=co, role='admin')
        self.client.force_login(user)
        self.assertContains(self.client.get(reverse('alerts')), 'Aucune alerte active.')

    def test_page_et_compteur(self):
        r = self.client.get(reverse('alerts'))
        self.assertContains(r, 'rupture de stock')
        self.assertContains(r, 'Recommandation')
        self.assertContains(r, 'Priorité haute')

    def test_baisse_du_chiffre_d_affaires(self):
        Sale.objects.all().delete()
        Sale.objects.create(company=self.co, reference='A', date=self.today - timedelta(days=45), total=100000, cost_total=60000)
        Sale.objects.create(company=self.co, reference='B', date=self.today - timedelta(days=5), total=20000, cost_total=12000)
        sync_alerts(self.co)
        self.assertTrue(self.co.alerts.filter(code='ca_baisse', resolved=False).exists())
