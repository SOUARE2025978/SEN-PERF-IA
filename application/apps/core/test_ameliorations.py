from datetime import date
from decimal import Decimal
from django.test import TestCase, Client
from django.contrib.auth.models import User
from apps.core.models import Company, Membership, Category, Product, Stock, StockMovement, Sale, SaleLine
from services.analytics.kpis import pct_change

class TestsAmeliorations(TestCase):
    def setUp(self):
        self.a=Company.objects.create(name='Boutique Test A')
        self.b=Company.objects.create(name='Boutique Test B')
        self.admin=User.objects.create_user('admin_stock',password='test123456')
        self.employee=User.objects.create_user('employee_stock',password='test123456')
        Membership.objects.create(user=self.admin,company=self.a,role='admin')
        Membership.objects.create(user=self.employee,company=self.a,role='employee')
        self.p=Product.objects.create(company=self.a,sku='ROB-01',name='Robe')
        self.other=Product.objects.create(company=self.b,sku='PRIV-01',name='Produit privé')
    def test_evolution_sans_reference_pas_inventee(self):
        self.assertIsNone(pct_change(250,0))
    def test_entree_et_sortie_de_stock(self):
        c=Client();c.force_login(self.admin)
        url='/stocks/mettre-a-jour/'
        for kind,qty in [('in',12),('out',4)]:
            r=c.post(url,{'product':self.p.pk,'movement_type':kind,'quantity':qty,'min_quantity':5,'reason':'Test'})
            self.assertEqual(r.status_code,302)
        self.assertEqual(Stock.objects.get(company=self.a,product=self.p).quantity,8)
        self.assertEqual(StockMovement.objects.filter(company=self.a).count(),2)
    def test_stock_insuffisant_refuse(self):
        c=Client();c.force_login(self.admin)
        c.post('/stocks/mettre-a-jour/',{'product':self.p.pk,'movement_type':'out','quantity':3,'min_quantity':2})
        self.assertFalse(Stock.objects.filter(company=self.a,product=self.p).exists())
        self.assertEqual(StockMovement.objects.filter(company=self.a).count(),0)
    def test_employe_ne_peut_modifier_stock(self):
        c=Client();c.force_login(self.employee)
        r=c.post('/stocks/mettre-a-jour/',{'product':self.p.pk,'movement_type':'in','quantity':9,'min_quantity':2})
        self.assertEqual(r.status_code,403)
        self.assertFalse(Stock.objects.filter(company=self.a,product=self.p).exists())
    def test_pas_de_stock_autre_entreprise(self):
        c=Client();c.force_login(self.admin)
        c.post('/stocks/mettre-a-jour/',{'product':self.other.pk,'movement_type':'in','quantity':9,'min_quantity':2})
        self.assertFalse(Stock.objects.filter(company=self.a,product=self.other).exists())
    def test_ventes_non_terminees_exclues_produits(self):
        s=Sale.objects.create(company=self.a,reference='PENDING-1',date=date.today(),status='pending',total=Decimal('50000'))
        SaleLine.objects.create(sale=s,product=self.p,quantity=5,unit_price=Decimal('10000'),unit_cost=Decimal('5000'))
        c=Client();c.force_login(self.admin)
        r=c.get('/analyses/produits/')
        self.assertEqual(r.status_code,200)
        p=next(p for p in r.context['rows'] if p.pk==self.p.pk)
        self.assertIsNone(p.qty)
