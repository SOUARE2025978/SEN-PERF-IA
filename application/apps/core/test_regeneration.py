from datetime import timedelta
from decimal import Decimal
from django.test import TestCase
from django.contrib.auth.models import User
from django.utils import timezone
from django.core.exceptions import ValidationError
from .models import Company, Membership, Product, Stock, Sale, SaleLine, StockMovement, Expense, Objective, DigitalMaturityAssessment, Customer
from services.operations import record_sale
from services.analytics.scoring import score_performance
from services.analytics.kpis import compute_kpis
from services.analytics.assistant_engine import answer_question
from services.analytics.rfm import customer_segments

class RegenerationTests(TestCase):
    def setUp(self):
        self.a=Company.objects.create(name='Entreprise A');self.b=Company.objects.create(name='Entreprise B')
        self.user=User.objects.create_user('responsable');Membership.objects.create(user=self.user,company=self.a,role='admin')
        self.employee=User.objects.create_user('employe');Membership.objects.create(user=self.employee,company=self.a,role='employee')
        self.p=Product.objects.create(company=self.a,sku='A',name='Article A',sale_price='1500.25',cost_price='1000.10')
        self.foreign=Product.objects.create(company=self.b,sku='B',name='Confidentiel B')
        Stock.objects.create(company=self.a,product=self.p,quantity=10,min_quantity=2)
        self.client.force_login(self.user)
        self.today=timezone.localdate()
    def header(self,ref='V-01'):return {'reference':ref,'date':self.today,'channel':'Boutique','customer':None}
    def lines(self,qty=2):return [{'product':self.p,'quantity':qty,'unit_price':Decimal('1500.25')}]
    def test_sale_updates_stock_totals_and_margin(self):
        sale=record_sale(self.a,self.header(),self.lines())
        self.assertEqual(sale.total,Decimal('3000.50'));self.assertEqual(sale.cost_total,Decimal('2000.20'))
        self.assertEqual(sale.margin,Decimal('1000.30'));self.assertEqual(Stock.objects.get(product=self.p).quantity,8)
        self.assertEqual(StockMovement.objects.get().quantity,-2)
    def test_insufficient_stock_rolls_back_all(self):
        with self.assertRaises(ValidationError):record_sale(self.a,self.header(),self.lines(11))
        self.assertEqual(Sale.objects.count(),0);self.assertEqual(StockMovement.objects.count(),0)
        self.assertEqual(Stock.objects.get(product=self.p).quantity,10)
    def test_duplicate_reference_does_not_reduce_stock_twice(self):
        record_sale(self.a,self.header(),self.lines())
        with self.assertRaises(ValidationError):record_sale(self.a,self.header(),self.lines())
        self.assertEqual(Stock.objects.get(product=self.p).quantity,8)
    def test_repeated_product_stock_checked_as_total(self):
        with self.assertRaises(ValidationError):record_sale(self.a,self.header(),self.lines(6)+self.lines(6))
        self.assertFalse(Sale.objects.exists())
    def test_foreign_product_refused(self):
        lines=[{'product':self.foreign,'quantity':1,'unit_price':Decimal('1')}]
        with self.assertRaises(ValidationError):record_sale(self.a,self.header(),lines)
    def test_foreign_customer_refused(self):
        header=self.header();header['customer']=Customer.objects.create(company=self.b,code='B',name='Client privé')
        with self.assertRaises(ValidationError):record_sale(self.a,header,self.lines())
    def test_employee_cannot_write(self):
        self.client.force_login(self.employee)
        for url in ['/ventes/nouvelle/','/produits/nouveau/','/depenses/nouvelle/','/objectifs/','/maturite-digitale/']:
            with self.subTest(url=url):self.assertEqual(self.client.post(url,{}).status_code,403)
    def test_company_isolation_in_ledger(self):
        Sale.objects.create(company=self.b,reference='VENTE-PRIVEE',date=self.today,total=9000)
        r=self.client.get('/ventes/journal/');self.assertNotContains(r,'VENTE-PRIVEE')
    def test_all_main_pages_render(self):
        urls=['/dashboard/','/diagnostic/','/objectifs/','/maturite-digitale/','/scores/','/analyses/ventes/','/analyses/produits/','/ventes/journal/','/ventes/nouvelle/','/produits/nouveau/','/depenses/nouvelle/','/stocks/','/finances/','/assistant/','/imports/','/previsions/','/rapports/','/simulateur/','/recommandations/','/analyses/clients/','/anomalies/','/alertes/','/parametres/']
        for url in urls:
            with self.subTest(url=url):self.assertEqual(self.client.get(url).status_code,200)
    def test_empty_company_score_unavailable(self):
        score=score_performance(compute_kpis(self.b,self.today));self.assertFalse(score['available']);self.assertEqual(score['coverage'],0)
    def test_first_sale_has_no_invented_growth(self):
        record_sale(self.a,self.header(),self.lines())
        score=score_performance(compute_kpis(self.a,self.today));self.assertNotIn('commercial',score['evaluated'])
    def test_product_creation_with_inventory(self):
        r=self.client.post('/produits/nouveau/',{'sku':'NEW','name':'Nouveau','sale_price':'2500','cost_price':'1500','initial_stock':8,'min_quantity':2})
        self.assertEqual(r.status_code,302);self.assertEqual(Stock.objects.get(product__sku='NEW').quantity,8)
    def test_product_negative_cost_rejected(self):
        self.client.post('/produits/nouveau/',{'sku':'NEG','name':'Négatif','sale_price':'1','cost_price':'-1','initial_stock':0,'min_quantity':2})
        self.assertFalse(Product.objects.filter(sku='NEG').exists())
    def test_sale_http_formset(self):
        payload={'reference':'HTTP-1','date':str(self.today),'channel':'Boutique','articles-TOTAL_FORMS':1,'articles-INITIAL_FORMS':0,'articles-MIN_NUM_FORMS':1,'articles-MAX_NUM_FORMS':50,'articles-0-product':self.p.pk,'articles-0-quantity':3,'articles-0-unit_price':'1500.25'}
        r=self.client.post('/ventes/nouvelle/',payload);self.assertEqual(r.status_code,302)
        self.assertEqual(Sale.objects.get(reference='HTTP-1').total,Decimal('4500.75'))
    def test_expense_enters_kpi(self):
        self.client.post('/depenses/nouvelle/',{'date':str(self.today),'category':'Transport','label':'Livraison','amount':'2500'})
        self.assertEqual(compute_kpis(self.a,self.today)['expenses'],2500)
    def test_objective_update_is_company_scoped(self):
        obj=Objective.objects.create(company=self.b,name='Privé',period_start=self.today,period_end=self.today,target_value=100)
        self.assertEqual(self.client.get(f'/objectifs/?modifier={obj.pk}').status_code,404)
    def test_maturity_score_and_history(self):
        payload={key:2 for key in ['tools','data','automation','security','customer','analytics']};payload['evidence']='Procédures et fichiers vérifiés en équipe.'
        self.assertEqual(self.client.post('/maturite-digitale/',payload).status_code,302)
        self.assertEqual(DigitalMaturityAssessment.objects.get().score,100)
    def test_rfm_ignores_pending_and_future(self):
        customer=Customer.objects.create(company=self.a,code='C1',name='Client')
        Sale.objects.create(company=self.a,customer=customer,reference='P',date=self.today,status='pending',total=8000)
        Sale.objects.create(company=self.a,customer=customer,reference='F',date=self.today+timedelta(days=1),total=9000)
        row=customer_segments(self.a,self.today)[0];self.assertEqual(row['frequency'],0);self.assertEqual(row['segment'],'Sans achat')
    def test_assistant_week_and_causes(self):
        record_sale(self.a,self.header(),self.lines())
        result=answer_question(self.a,'Pourquoi mes ventes baissent cette semaine ?',self.today)
        self.assertEqual(result['period_days'], self.today.weekday() + 1);self.assertIn('ne prouvent pas',result['answer'])
    def test_csrf_required_for_sale(self):
        from django.test import Client
        client=Client(enforce_csrf_checks=True);client.force_login(self.user)
        self.assertEqual(client.post('/ventes/nouvelle/',{}).status_code,403)

    def test_mixed_decimal_float_evolution(self):
        from services.analytics.kpis import pct_change
        self.assertEqual(pct_change(120.0,Decimal('100')),20.0)
    def test_dashboard_and_exports_with_previous_month_data(self):
        record_sale(self.a,self.header(),self.lines())
        Sale.objects.create(company=self.a,reference='OLD',date=self.today.replace(day=1)-timedelta(days=1),total=1000)
        for fmt in ['pdf','png','xlsx','csv','json','html']:
            with self.subTest(fmt=fmt):
                response=self.client.get('/tableau-de-bord/export/'+fmt+'/')
                self.assertEqual(response.status_code,200);self.assertGreater(len(response.content),100)
    def test_export_empty_score_is_not_zero(self):
        from services.analytics.dashboard import dashboard_data
        from services.exporting.dashboard import snapshot
        data=snapshot(self.b,dashboard_data(self.b,self.today))
        self.assertIsNone(next(value for label,value,unit in data['indicateurs'] if label=='Score partiel'))

    def test_sale_form_does_not_accept_foreign_product(self):
        payload={'reference':'HTTP-X','date':str(self.today),'channel':'Boutique','articles-TOTAL_FORMS':1,'articles-INITIAL_FORMS':0,'articles-MIN_NUM_FORMS':1,'articles-MAX_NUM_FORMS':50,'articles-0-product':self.foreign.pk,'articles-0-quantity':1,'articles-0-unit_price':'1'}
        response=self.client.post('/ventes/nouvelle/',payload)
        self.assertEqual(response.status_code,200);self.assertFalse(Sale.objects.exists())
    def test_future_sale_is_rejected(self):
        payload={'reference':'FUTURE','date':str(self.today+timedelta(days=1)),'channel':'Boutique','articles-TOTAL_FORMS':1,'articles-INITIAL_FORMS':0,'articles-MIN_NUM_FORMS':1,'articles-MAX_NUM_FORMS':50,'articles-0-product':self.p.pk,'articles-0-quantity':1,'articles-0-unit_price':'1'}
        self.client.post('/ventes/nouvelle/',payload);self.assertFalse(Sale.objects.exists())
    def test_invalid_objective_dates_rejected(self):
        self.client.post('/objectifs/',{'name':'Impossible','period_start':str(self.today),'period_end':str(self.today-timedelta(days=1)),'target_value':100,'actual_value':0})
        self.assertFalse(Objective.objects.exists())
    def test_scripts_in_sales_channel_are_escaped(self):
        Sale.objects.create(company=self.a,reference='XSS',date=self.today,channel='</script><script>alert(1)</script>',total=1)
        response=self.client.get('/analyses/ventes/')
        self.assertNotContains(response,'</script><script>alert(1)</script>')

    def test_stale_forecast_is_refused(self):
        from services.ml.forecast import run_revenue_forecast
        for day in range(30):
            Sale.objects.create(company=self.a,reference=f'HIST-{day}',date=self.today-timedelta(days=day+12),total=1000)
        result=run_revenue_forecast(self.a,7)
        self.assertFalse(result['ok']);self.assertIn('Actualisez',result['message'])
