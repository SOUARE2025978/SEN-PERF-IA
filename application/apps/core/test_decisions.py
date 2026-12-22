import os
from datetime import date, timedelta
from unittest.mock import patch
from django.test import TestCase
from django.urls import reverse
from services.analytics import agent, decisions
from .models import Company, Sale, SaleLine, Customer, Product, User, Membership, Stock, Expense


@patch.dict(os.environ,{'SENPERF_AGENT_ONLINE':'0','ANTHROPIC_API_KEY':'','SENPERF_AGENT_KEY':''})
class DecisionsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.day=date(2026,11,16)
        cls.co=co=Company.objects.create(name='Essai')
        cls.account=User.objects.create_user('essai')
        Membership.objects.create(user=cls.account,company=co,role='admin')
        x=Customer.objects.create(company=co,name='Nom caché',code='CL12')
        y=Customer.objects.create(company=co,name='Autre',code='CL33')
        p=Product.objects.create(company=co,name='Produit A',sku='A')
        v=Product.objects.create(company=co,name='Produit B',sku='B')
        Stock.objects.create(company=co,product=p,quantity=1,min_quantity=3)
        Stock.objects.create(company=co,product=v,quantity=9,min_quantity=2)
        for i in range(14):
            is_a=i%2==0
            s=Sale.objects.create(company=co,reference=str(i),date=cls.day-timedelta(days=i),
                 total=1000 if is_a else 2000,cost_total=300 if is_a else 1200,
                 channel='Comptoir' if is_a else 'WhatsApp professionnel',customer=x if i>=7 and is_a else y)
            SaleLine.objects.create(sale=s,product=p if is_a else v,quantity=1,unit_price=s.total,unit_cost=s.cost_total)
        Expense.objects.create(company=co,amount=10000,date=cls.day,category='Transport',label='Essai')
        Sale.objects.create(company=co,reference='annule',date=cls.day,status='cancelled',total=987654)
        other=Company.objects.create(name='Autre')
        Sale.objects.create(company=other,reference='autre',date=cls.day,channel='Secret',total=987654)

    def ask(self,q,history=None,role='admin'):
        return agent.run(self.co,q,self.day,role,7,history or [])

    def test_equilibre(self):
        r=self.ask('Comment sortir du rouge ?')
        self.assertIn('19.231 F CFA',r['answer'])
        self.assertIn('9.231 F CFA',r['answer'])
        self.assertIn('7 commandes',r['answer'])

    def test_classement_taux(self):
        r=self.ask('Quel canal est le plus rentable ?')
        self.assertIn('Comptoir',r['agent']['rows'][0][0])
        self.assertEqual('70,0 %',r['agent']['rows'][0][2])
        self.assertNotIn('Secret',r['answer'])

    def test_classement_produit(self):
        r=self.ask('Quel produit génère le plus de marge brute ?')
        self.assertEqual(r['agent']['rows'][0][2],'2.800 F CFA')
        self.assertIn('Produit A',r['agent']['rows'][0][0])
        r=self.ask('Quel est mon pire produit en marge brute ?')
        self.assertIn('Produit B',r['agent']['rows'][0][0])

    def test_vente_incoherente(self):
        SaleLine.objects.filter(sale__reference='0').update(quantity=10)
        self.assertIn('suspendu',self.ask('Produit le plus rentable ?')['answer'])

    def test_cout_incomplet(self):
        SaleLine.objects.filter(sale__reference='0').update(historical_verified=False)
        self.assertIn('indéterminé', self.ask('Quel seuil de rentabilité ?')['answer'])
        self.assertIn('incomplets', self.ask('Quel canal est le plus rentable ?')['answer'])

    def test_periode_implicite(self):
        r=self.ask('Quels clients relancer sur 7 jours ?')
        self.assertIn('CL12',r['answer'])
        self.assertNotIn('Nom caché',r['answer'])
        second=self.ask('Et sur 5 jours ?',[r])
        self.assertEqual(second['period_days'],5)
        self.assertEqual(second['agent']['decision'],'relance')

    def test_quantite(self):
        r=self.ask('Que commander pour les 14 prochains jours ?')
        self.assertEqual(r['period_days'],7)
        self.assertEqual(r['agent']['rows'][0][1:],['1','8','+7'])
        self.assertIn('1 à 90',self.ask('Que commander pour 95 jours ?')['answer'])

    def test_charges(self):
        a=self.ask('Et si je réduis le transport de 10 % ?')
        b=self.ask('Et à 15 % ?',[a])
        self.assertIn('1.500 F CFA',b['agent']['scenario'])
        self.assertIn('Transport',b['agent']['scenario'])
        self.assertNotIn('économie',self.ask('Et si je baisse le prix de 15 % ?')['answer'])

    def test_compare(self):
        r=self.ask('Compare WhatsApp et le comptoir')
        self.assertIn('2.000 F CFA',r['answer'])
        self.assertEqual(len(r['agent']['rows']),2)

    def test_mois(self):
        r=self.ask('Compare octobre et novembre 2026')
        self.assertEqual(r['period_days'],16)
        self.assertIn('16/10/2026',r['agent']['previous'])
        self.assertEqual(self.ask('Compare décembre 2026 et janvier 2027')['period_days'],None)
        self.assertEqual(self.ask('Compare février et mars 2024')['period_days'],29)

    def test_droits(self):
        for q in ['Qui relancer ?', 'Quel produit est le plus rentable ?', 'Quel est le canal le plus rentable ?', 'Quel seuil de rentabilité ?', 'Ma prévision est-elle fiable ?']:
            self.assertEqual(self.ask(q,role='employee')['source'],'Droits du compte',q)
        self.assertNotIn('Marge brute',self.ask('Compare WhatsApp et le comptoir',role='employee')['answer'])

    def test_base_vide(self):
        self.co=Company.objects.create(name='Vide')
        for q in ['Quel seuil de rentabilité ?','Que commander ?', 'Qui relancer ?', 'Quel canal est rentable ?', 'Mes prévisions sont-elles fiables ?']:
            self.assertNotIn('0 F CFA',self.ask(q)['answer'])

    def test_acces_simule_et_noms(self):
        with patch.dict(os.environ,{'SENPERF_AGENT_ONLINE':'1','SENPERF_AGENT_KEY':'exemple'}),patch.object(agent,'_request') as api:
            api.return_value=[dict(type='tool_use',name='orienter',input={'calcul':'equilibre'})]
            ans=agent.dispatch(self.co,'Aide mon commerce abc@test.test',self.day,'admin',7,[])
            self.assertIn('19.231 F CFA',ans['answer'])
            self.assertNotIn('abc@test.test',str(api.call_args))
            self.assertNotIn('CL12',str(api.call_args))
            self.assertIsNone(agent.dispatch(self.co,'Aide',self.day,'employee',7,[]))
            api.return_value=[dict(type='tool_use',name='orienter',input={'calcul':'effacer'})]
            self.assertIsNone(agent.dispatch(self.co,'Aide',self.day,'admin',7,[]))
            api.side_effect=TimeoutError
            self.assertIsNone(agent.dispatch(self.co,'Aide',self.day,'admin',7,[]))
            self.assertEqual(self.co.sales.count(),15)

    def test_formulations(self):
        self.assertEqual(decisions.nearest('qui a arrete de commander'),'relance')
        self.assertEqual(decisions.nearest('parle moi de la meteo'),'')
        self.assertTrue(agent.should_run('Compare janvier 2025 et février 2025',[]))

    def test_api(self):
        self.client.force_login(self.account)
        r=self.client.post(reverse('assistant_inline'),dict(question='Quels clients relancer ?')).json()
        self.assertEqual(r['agent']['decision'],'relance')
        self.assertEqual(len(r['agent']['suggestions']),2)

