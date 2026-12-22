from datetime import date, timedelta
from django.test import TestCase, Client
from django.contrib.auth.models import User
from apps.core.models import Company,Membership,Sale,Expense,Stock,Product,Category
from services.analytics.kpis import compute_kpis
from services.ml.forecast import run_revenue_forecast
class CoreTests(TestCase):
    def setUp(self):
        self.u=User.objects.create_user('u',password='StrongPass2026!'); self.c=Company.objects.create(name='Test SARL'); Membership.objects.create(user=self.u,company=self.c,role='admin')
    def test_dashboard_requires_login(self): self.assertEqual(Client().get('/dashboard/').status_code,302)
    def test_company_isolation(self):
        other=Company.objects.create(name='Autre SARL'); self.assertEqual(Sale.objects.filter(company=self.c).count(),0); self.assertEqual(Sale.objects.filter(company=other).count(),0)
    def test_kpis_empty(self):
        k=compute_kpis(self.c,date.today()); self.assertEqual(k['revenue'],0); self.assertEqual(k['orders'],0)
    def test_forecast_insufficient(self): self.assertFalse(run_revenue_forecast(self.c,30)['ok'])
    def test_authenticated_dashboard(self):
        c=Client(); self.assertTrue(c.login(username='u',password='StrongPass2026!')); self.assertEqual(c.get('/dashboard/').status_code,200)
