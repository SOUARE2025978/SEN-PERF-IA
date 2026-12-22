import base64
from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from services.analytics import agent
from services.analytics.alerts import sync_alerts,visible_alerts
from services.analytics.kpis import compute_kpis
from services.analytics.scoring import score_performance
from services.analytics.recommendations import refresh_recommendations
from services.analytics.rfm import customer_segments
from services.ml.forecast import run_revenue_forecast
from .models import Company,User,Membership,Expense,Sale,Product,Stock,SaleLine,Customer,Simulation,SecondFactor
from .importing import import_rows
from .plans import review
from .double_acces import pin


@patch.dict('os.environ',{'SENPERF_AGENT_ONLINE':'0','ANTHROPIC_API_KEY':''})
class JuryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.today=timezone.localdate()
        cls.u=User.objects.create_user('jury',password='Controle-Entreprises!27')
        cls.co=Company.objects.create(name='Atelier')
        Membership.objects.create(company=cls.co,user=cls.u,role='admin')
        cls.p=Product.objects.create(company=cls.co,name='Jus',sku='J',cost_price=700)
        Stock.objects.create(company=cls.co,product=cls.p,quantity=3000,min_quantity=20)

    def setUp(self):
        self.client.force_login(self.u)

    def sale(self,i=0,total=1000000,cost=400000,customer=None):
        return Sale.objects.create(company=self.co,date=self.today-timedelta(days=i),
            reference=str(Sale.objects.count()),total=total,cost_total=cost,customer=customer)

    def loss(self):
        self.sale()
        for n,v in [('Transport',100000),('Loyer',700000)]:
            Expense.objects.create(company=self.co,category=n,label=n,date=self.today,amount=v)

    def k(self):
        return compute_kpis(self.co,self.today)

    def test_perte(self):
        self.loss()
        self.assertEqual(self.k()['estimated_result'],-200000)
        self.assertFalse(score_performance(self.k())['available'])
        dash=self.client.get(reverse('dashboard'))
        self.assertContains(dash,'Résultat déficitaire')
        self.assertContains(dash,'Score indisponible')
        self.sale(30,400000)
        s=score_performance(self.k())
        self.assertTrue(s['available'])
        self.assertLessEqual(s['global_score'],49)
        sync_alerts(self.co)
        self.assertTrue(self.co.alerts.filter(code='resultat_negatif',resolved=False).exists())
        self.assertFalse(visible_alerts(self.co,'employee').filter(code='resultat_negatif').exists())
        self.co.expenses.filter(category='Loyer').delete()
        sync_alerts(self.co)
        self.assertFalse(self.co.alerts.filter(code='resultat_negatif',resolved=False).exists())

    def test_seuil_inclus(self):
        self.sale(30)
        self.sale(0,900000)
        sync_alerts(self.co)
        self.assertTrue(self.co.alerts.filter(code='ca_baisse').exists())
        self.assertTrue(refresh_recommendations(self.co,self.k()).filter(title__startswith='Baisse').exists())
        self.assertContains(self.client.get(reverse('diagnostic')),'Analyser la baisse')

    def test_absence(self):
        self.sale(30)
        self.assertIsNone(self.k()['revenue_change'])
        sync_alerts(self.co)
        self.assertFalse(self.co.alerts.filter(code='ca_baisse').exists())
        self.assertFalse(score_performance(self.k())['available'])
        self.assertNotContains(self.client.get(reverse('diagnostic')),'Analyser la baisse')

    def test_import_cost(self):
        row=dict(reference='X',date=self.today.isoformat(),product_sku='J',unit_price=1000,quantity=10,unit_cost=500,channel='En ligne')
        job=import_rows(self.co,self.u,'sales',[row])
        self.assertEqual(job.rows_valid,1)
        s=self.co.sales.get()
        self.assertEqual((s.total,s.cost_total,s.channel),(10000,5000,'En ligne'))
        self.assertEqual(import_rows(self.co,self.u,'sales',[row]).duplicates,1)
        self.assertEqual(import_rows(self.co,self.u,'sales',[dict(row,unit_cost=850)]).details['rejected'],1)
        self.assertEqual(self.k()['margin'],5000)

    def test_import_incomplet_et_correction(self):
        row=dict(reference='Y',date=self.today.isoformat(),product_sku='J',unit_price=1000,quantity=10)
        job=import_rows(self.co,self.u,'sales',[row])
        self.assertLess(job.quality_score,100)
        self.assertTrue(self.k()['quality']['cost_checks'])
        self.assertContains(self.client.post(reverse('simulator'),dict(price_change=5,volume_change=0,cost_change=0)),'Simulation suspendue')
        self.assertFalse(Simulation.objects.exists())
        result=import_rows(self.co,self.u,'sales',[dict(row,unit_cost=500,channel='Web')])
        self.assertEqual(result.details['updated'],1)
        self.assertFalse(self.k()['quality']['cost_checks'])
        self.assertEqual(self.co.sales.get().cost_total,5000)
        self.assertEqual(self.co.sales.get().lines.count(),1)

    def test_categorie_ia(self):
        self.loss()
        d=agent.run(self.co,'Et si je réduis uniquement les charges de transport de 10 % ?',self.today,'admin',30,[])
        self.assertIn('10.000 F CFA',d['agent']['scenario'])
        self.assertIn('-190.000 F CFA',d['agent']['scenario'])
        self.assertIn('10.000 F CFA',agent.run(self.co,'Et sur 7 jours ?',self.today,'admin',30,[d])['agent']['scenario'])
        for target in ['voyage','loyer et de transport']:
            d=agent.run(self.co,f'Et si je réduis mes charges de {target} de 10 % ?',self.today,'admin',30,[])
            self.assertIn('suspendue',d['agent']['scenario'])

    def test_action(self):
        self.loss()
        r=self.client.post(reverse('recommendations'),dict(action='Optimiser les trajets',owner='Logistique',metric='expenses',category='Transport',target=85000))
        self.assertEqual(r.status_code,302)
        plan=self.co.plans.get()
        self.assertEqual(plan.baseline,100000)
        Expense.objects.create(company=self.co,date=self.today+timedelta(days=1),amount=88000,category='Transport',label='Essence')
        self.assertFalse(next(review(self.co)).measured)
        with patch('apps.core.plans.timezone.localdate',return_value=self.today+timedelta(days=31)):
            self.assertEqual(next(review(self.co)).progress,80)
        self.co.period_days=7
        self.assertEqual(list(review(self.co)),[])

    def test_rfm(self):
        for i in range(6):
            c=Customer.objects.create(company=self.co,name=f'Test {i}',code=str(i))
            self.sale(i,total=1000 if i!=0 else 90000,customer=c)
        before=customer_segments(self.co,self.today)[0]
        self.assertEqual(before['segment'],'Forte valeur')
        self.assertEqual(before['rfm'],customer_segments(self.co,self.today,record_id=before['customer'].pk)[0]['rfm'])

    def test_fermetures(self):
        day=self.today-timedelta(days=5)
        Sale.objects.bulk_create([Sale(company=self.co,date=self.today-timedelta(days=i),reference=str(i),total=2000,cost_total=500) for i in range(90) if i!=5])
        self.assertFalse(run_revenue_forecast(self.co,7,90)['ok'])
        self.co.closed_dates=[day.isoformat(),(self.today+timedelta(days=1)).isoformat()]
        out=run_revenue_forecast(self.co,7,90)
        self.assertTrue(out['ok'])
        self.assertEqual(out['future_values'][0],0)
        self.assertGreaterEqual(out['rolling_windows'],2)
        self.assertEqual(len(out['daily_bands']),7)

    def test_totp(self):
        url=reverse('double_acces')
        login=reverse('login')
        auth=dict(username=self.u.username,password='Controle-Entreprises!27')
        r=self.client.post(url,auth)
        secret=base64.b32decode(r.context['secret'])
        with patch('apps.core.double_acces.time.time',return_value=2000000000):
            # Horloge cohérente pour le début et la fin de l’inscription.
            r=self.client.post(url,auth)
            if r.context and r.context['secret']:
                secret=base64.b32decode(r.context['secret'])
            step=2000000000//30
            self.client.post(url,dict(auth,otp=pin(secret,step)))
            self.assertTrue(SecondFactor.objects.filter(user=self.u).exists())
            self.client.logout()
            self.assertEqual(self.client.post(login,auth).url,reverse('challenge'))
            self.assertNotIn('_auth_user_id',self.client.session)
            self.client.post(reverse('challenge'),dict(otp=pin(secret,step)))
            self.assertNotIn('_auth_user_id',self.client.session)
            self.client.post(reverse('challenge'),dict(otp=pin(secret,step+1)))
            self.assertEqual(self.client.session['_auth_user_id'],str(self.u.pk))

    def test_api_absences_et_droits(self):
        self.sale(cost=0)
        r=self.client.get(reverse('api_kpis')).json()
        self.assertIsNone(r['estimated_result'])
        self.assertIsNone(r['margin'])
        self.assertIsNone(r['expenses'])
        Membership.objects.filter(user=self.u).update(role='employee')
        r=self.client.get(reverse('api_kpis')).json()
        for key in ('loss','thin_margin','result_ready','expenses','margin'):
            self.assertNotIn(key,r)

    def test_rappel_poste_ia(self):
        self.loss()
        d=agent.run(self.co,'Et si je réduis uniquement le transport de 10 % ?',self.today,'admin',30,[])
        self.assertIn('10.000 F CFA',d['agent']['scenario'])
        other=agent.run(self.co,'Et le loyer ?',self.today,'admin',30,[d])
        self.assertIn('70.000 F CFA',other['agent']['scenario'])

    def test_ancienne_ligne_a_verifier(self):
        sale=self.sale(total=1000,cost=700)
        SaleLine.objects.create(sale=sale,product=self.p,quantity=1,unit_price=1000,unit_cost=700,historical_verified=False)
        self.assertTrue(self.k()['quality']['cost_checks'])
        row=dict(reference=sale.reference,date=self.today.isoformat(),product_sku='J',unit_price=1000,quantity=1,channel='Web',unit_cost=500)
        self.assertEqual(import_rows(self.co,self.u,'sales',[row]).details['updated'],1)
        self.assertFalse(self.k()['quality']['cost_checks'])
        self.assertEqual(self.k()['margin'],500)

    def test_context_externe_limite(self):
        import json
        from unittest.mock import MagicMock
        from services.analytics import llm
        response=MagicMock()
        response.__enter__.return_value.read.return_value=b'{"content":[{"type":"text","text":"ok"}]}'
        with patch.dict('os.environ',{'ANTHROPIC_API_KEY':'fictif'}),patch('urllib.request.urlopen',return_value=response) as post:
            llm.ask(self.co,'Données de personne@example.test',self.today,history=[dict(role='user',text='conversation privée')])
            payload=json.loads(post.call_args.args[0].data)
            for secret in ('conversation privée','personne@example.test',self.co.name):
                self.assertNotIn(secret,str(payload))
