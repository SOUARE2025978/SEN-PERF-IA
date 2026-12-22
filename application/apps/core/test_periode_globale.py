from datetime import timedelta
from django.test import TestCase,Client
from django.urls import reverse
from django.utils import timezone
from django.core.cache import cache
from .models import User,Company,Membership,Sale,Expense,Product,Customer,Stock
from services.analytics.llm import build_context


class PeriodeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.today=timezone.localdate()
        self.co=Company.objects.create(name='Atelier')
        self.user=User.objects.create_user('test')
        Membership.objects.create(company=self.co,user=self.user,role='admin')
        self.client.force_login(self.user)
        c=Customer.objects.create(company=self.co,name='Awa',code='A')
        p=Product.objects.create(company=self.co,name='Pomme',sku='P')
        Stock.objects.create(company=self.co,product=p,quantity=50,min_quantity=2)
        for n in [0,6,7,29,30,89,90,179,180,364,365]:
            day=self.today-timedelta(days=n)
            sale=Sale.objects.create(company=self.co,date=day,total=100,cost_total=60,reference=f'V{n}',customer=c)
            sale.lines.create(product=p,quantity=1,unit_price=100,unit_cost=60)
            Expense.objects.create(company=self.co,date=day,amount=10,category='Transport')

    def choose(self,n):
        return self.client.get(reverse('dashboard'),{'jours':n})

    def test_bornes_inclusives(self):
        for n,count in [(7,2),(30,4),(90,6),(180,8),(365,10)]:
            with self.subTest(n=n):
                self.assertEqual(self.choose(n).context['k']['orders'],count)
                for page in ('finance','diagnostic','sales','simulator','dashboard'):
                    k=self.client.get(reverse(page)).context['k']
                    self.assertEqual((k['orders'],k['revenue'],k['expenses'],k['margin']),(count,count*100,count*10,count*40))
                self.assertEqual(self.client.get(reverse('api_kpis')).json()['orders'],count)
                self.assertEqual(self.client.get(reverse('reports')).context['days'],n)
                self.assertEqual(self.client.get(reverse('scores')).context['days'],n)
                self.assertEqual(self.client.get(reverse('products')).context['rows'][0].qty,count)
                self.assertEqual(self.client.get(reverse('customers')).context['segments'][0]['frequency'],count)
                self.assertEqual(self.client.get(reverse('stocks')).context['rows'][0].sold,count)
                self.assertEqual(self.client.get(reverse('sales_ledger')).context['page'].paginator.count,count)
                self.assertEqual(self.client.get(reverse('dashboard_export',args=['json'])).json()['periode_indicateurs']['jours'],n)

    def test_sessions(self):
        other=Client()
        other.force_login(self.user)
        self.choose(7)
        other.get(reverse('dashboard'),{'jours':90})
        self.assertEqual(self.client.get(reverse('finance')).context['days'],7)
        self.assertEqual(other.get(reverse('finance')).context['days'],90)
        self.assertEqual(set(self.co.recommendations.values_list('period_days',flat=True)),{7,90})

    def test_assistant(self):
        self.choose(7)
        self.assertEqual(self.client.post(reverse('assistant_inline'),{'question':'Mon CA ?'}).json()['period_days'],7)
        self.assertContains(self.client.get(reverse('products')),'name="jours" value="7"')
        self.assertEqual(build_context(self.co,self.today,period=(self.today-timedelta(days=6),self.today))['indicateurs_periode']['nombre_ventes'],2)

    def test_previsions_limitees(self):
        self.choose(7)
        self.assertContains(self.client.get(reverse('predictions')),'trop courte')
        self.assertFalse(self.co.forecasts.filter(period_days=7).exists())

    def test_import_et_historique(self):
        self.choose(7)
        url=reverse('dataset_browse',args=['sales'])
        self.assertEqual(self.client.get(url).context['total'],2)
        self.assertEqual(self.client.get(url,{'tout':1}).context['total'],11)
        self.assertEqual(self.client.get(reverse('imports')).context['donnees'][0]['count'],11)

    def test_retrait_rubrique(self):
        self.assertEqual(self.client.get('/prix-du-marche/').status_code,404)
        self.assertNotContains(self.choose(30),'Prix du marché')
        self.assertFalse(self.client.get(reverse('global_search'),{'q':'prix du marché'}).json()['results'])
