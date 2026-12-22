import json
import os
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from services.analytics import agent
from services.analytics.automatic import sales_signature
from .models import (Company, User, Membership, Sale, SaleLine, Customer, Product,
                     Stock, Expense, Forecast, ChatTurn)


@patch.dict(os.environ,{'SENPERF_AGENT_ONLINE':'0','SENPERF_AGENT_KEY':'','ANTHROPIC_API_KEY':''})
class AgentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.co=Company.objects.create(name='Atelier privé')
        cls.u=User.objects.create_user('lecture')
        Membership.objects.create(user=cls.u,company=cls.co,role='admin')
        cls.today=timezone.localdate()
        cls.p=Product.objects.create(company=cls.co,sku='X',name='Jus spécial')
        cls.c=Customer.objects.create(company=cls.co,code='AA',name='Client confidentiel')
        for i,total,expenses in [(0,8000,2000),(7,10000,1200)]:
            d=cls.today-timedelta(days=i)
            s=Sale.objects.create(company=cls.co,reference=str(i),date=d,total=total,cost_total=4000,customer=cls.c)
            SaleLine.objects.create(sale=s,product=cls.p,quantity=2,unit_price=total/2,unit_cost=2000)
            Expense.objects.create(company=cls.co,date=d,amount=expenses,label='Transport',category='Carburant')
        Stock.objects.create(company=cls.co,product=cls.p,quantity=0,min_quantity=5)
        another=Company.objects.create(name='Autre')
        Sale.objects.create(company=another,date=cls.today,total=777777)
        Sale.objects.create(company=cls.co,date=cls.today,total=888888,status='cancelled',reference='AN')

    def ask(self,q='Analyser ma performance',role='admin',days=7,history=None):
        return agent.run(self.co,q,self.today,role,days,history or [])

    def test_equivalent_intervals_and_business_scope(self):
        response=self.ask()
        report=response['agent']
        self.assertEqual(report['rows'][0],['Chiffre d’affaires','10.000 F CFA','8.000 F CFA','-20,0 %'])
        self.assertIn(['Résultat estimé','4.800 F CFA','2.000 F CFA','-58,3 %'],report['rows'])
        self.assertEqual(len(report['tools']),7)
        self.assertIn('Jus spécial',response['answer'])
        self.assertNotIn('Client confidentiel',response['answer'])
        self.assertIn('Carburant',response['answer'])
        self.assertNotIn('777.777',response['answer'])
        self.assertIn('2.000 F CFA',report['cards'][0]['finding'])

    def test_rights(self):
        result=self.ask(role='employee')
        self.assertNotIn('Marge brute',result['answer'])
        self.assertNotIn('Carburant',result['answer'])
        self.assertNotIn('Clients',result['agent']['tools'])
        self.assertEqual(self.ask('Analyse mes charges','employee')['source'],'Droits du compte')

    def test_unreconciled_items(self):
        SaleLine.objects.filter(sale__date=self.today).update(quantity=1)
        d=self.ask()
        self.assertIn('suspendu',d['answer'])
        self.assertNotIn('produits',[c['key'] for c in d['agent']['cards']])

    def test_missing_values(self):
        Sale.objects.filter(company=self.co).update(cost_total=0)
        Expense.objects.all().delete()
        d=self.ask()
        self.assertIn('Coûts de vente incomplets',d['answer'])
        self.assertIn(['Résultat estimé','—','—','—'],d['agent']['rows'])
        self.assertIn('Aucune dépense',d['answer'])

    def test_empty(self):
        self.co=Company.objects.create(name='Neuve')
        d=self.ask()
        self.assertIn('Aucune vente terminée',d['answer'])
        self.assertNotIn('0 F CFA',d['answer'])

    def test_historical_and_invalid(self):
        d=self.ask('Bilan hier')
        self.assertIn('Stock actuel exclu',d['answer'])
        self.assertNotIn('Jus spécial',d['answer'])
        self.assertEqual(self.ask('Diagnostic du 31/02/2026')['period_days'],None)
        self.assertEqual(self.ask('Bilan 2099')['period_days'],None)

    def test_forecast_needs_valid_holdout_and_revision(self):
        f=Forecast.objects.create(company=self.co,indicator='Chiffre d’affaires',model_name='Test',
              payload=dict(ok=True,revision=sales_signature(self.co),projected_total=52174,wape=12.2))
        self.assertNotIn('52.174',self.ask(days=30)['answer'])
        f.payload['tested_count']=8
        f.save()
        self.assertIn('52.174',self.ask(days=30)['answer'])
        self.assertNotIn('52.174',self.ask(days=7)['answer'])
        Sale.objects.filter(reference='0').update(total=5000)
        self.assertNotIn('52.174',self.ask(days=30)['answer'])

    def test_simulation(self):
        q='Et si je réduis mes charges de 10 % ?'
        self.assertTrue(agent.should_run(q,[]))
        scenario=self.ask(q)['agent']['scenario']
        self.assertIn('200 F CFA',scenario)
        self.assertIn('2.200 F CFA',scenario)
        for bad in ['0','140','-1','10 % et 20']:
            self.assertIn('Précisez',self.ask(q.replace('10',bad))['agent']['scenario'])
        self.assertEqual(self.co.expenses.get(date=self.today).amount,2000)

    def test_history_follow_and_retry(self):
        self.client.force_login(self.u)
        url=reverse('assistant_inline')
        params=dict(question='Pourquoi mon chiffre d’affaires baisse ?',jours=30,request_id=str(uuid4()))
        first=self.client.post(url,params).json()
        self.assertEqual(self.client.post(url,params).json()['agent'],first['agent'])
        self.assertEqual(ChatTurn.objects.count(),1)
        thread=first['thread']['id']
        second=self.client.post(url,dict(question='Et sur 7 jours ?',thread=thread)).json()
        self.assertEqual(second['period_days'],7)
        self.assertEqual(second['agent']['focus'],['ventes'])
        log=self.client.get(reverse('chat_thread',args=[thread])).json()['messages']
        self.assertEqual(log[-1]['agent'],second['agent'])
        self.assertEqual(self.client.post(url,dict(question='Mon CA ?')).json()['period_days'],30)

    @patch.dict(os.environ,{'SENPERF_AGENT_ONLINE':'1','ANTHROPIC_API_KEY':'test'})
    @patch('services.analytics.agent._request')
    def test_plan_and_privacy(self,model):
        model.side_effect=[[{'type':'tool_use','name':'charges','id':'a','input':{}}],
                           [{'type':'tool_use','name':'conclure','id':'b','input':{'axes':['charges']}}]]
        d=self.ask()
        self.assertEqual(model.call_count,2)
        self.assertIn('Agent connecté',d['source'])
        sent=json.dumps(model.call_args.args,ensure_ascii=False)
        for secret in ['Client confidentiel','Carburant','Atelier privé','Jus spécial']:
            self.assertNotIn(secret,sent)
        self.assertIn('depenses',sent)

    @patch.dict(os.environ,{'SENPERF_AGENT_ONLINE':'1','ANTHROPIC_API_KEY':'test'})
    @patch('services.analytics.agent._request')
    def test_untrusted_tool_or_timeout(self,model):
        for key in ['supprimer','charges','__init__']:
            model.return_value=[{'type':'tool_use','name':key,'input':{},'id':'a'}]
            d=self.ask(role='employee')
            self.assertIn('indisponible',d['source'])
            self.assertNotIn('Carburant',d['answer'])
        model.side_effect=TimeoutError
        self.assertIn('Agent local',self.ask()['source'])
        self.assertEqual(self.co.sales.count(),3)

    @patch.dict(os.environ,{'SENPERF_AGENT_ONLINE':'0','ANTHROPIC_API_KEY':'test'})
    @patch('services.analytics.agent._request')
    def test_opt_in(self,model):
        self.ask()
        self.co.is_demo=True
        with patch.dict(os.environ,{'SENPERF_AGENT_ONLINE':'1'}):
            self.ask()
        model.assert_not_called()

    def test_followup_scenario(self):
        first=self.ask('Et si je réduis mes dépenses de 10 % sur 7 jours ?',days=30)
        history=[first]
        self.assertIn('200 F CFA',first['agent']['scenario'])
        d=self.ask('Et sur 30 jours ?',history=history,days=30)
        self.assertIn('320 F CFA',d['agent']['scenario'])
        self.assertEqual(self.ask('Et les produits ?',history=history,days=30)['period_days'],7)
        self.assertEqual(self.ask('Et les produits ?',history=history,days=90)['period_days'],90)

    def test_requested_stock_never_replaced_by_sales(self):
        Stock.objects.all().delete()
        d=self.ask('Analyse mes stocks')
        self.assertEqual(d['agent']['cards'][0]['key'],'stocks')
        self.assertIn('insuffisantes',d['agent']['cards'][0]['finding'])


class AgentSetupTests(TestCase):
    def configure(self,answer):
        from django.core.management import call_command
        from io import StringIO
        with patch('builtins.input',side_effect=['1','test-model']),patch('getpass.getpass',return_value='secret-fictif'),patch(
                'services.analytics.agent._request',return_value=answer):
            call_command('configurer_agent',stdout=StringIO())

    def test_save_then_remove_only_dedicated_secret(self):
        from .management.commands.configurer_agent import save_config
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as root,self.settings(BASE_DIR=root):
            path=Path(root)/'.env'
            path.write_text('EMAIL_HOST=mail.test\nSENPERF_AGENT_ONLINE=0\n')
            self.configure([dict(type='tool_use',name='ventes')])
            self.assertIn('SENPERF_AGENT_ONLINE=1',path.read_text())
            self.assertEqual(path.read_text().count('SENPERF_AGENT_ONLINE'),1)
            self.assertIn('secret-fictif',path.read_text())
            save_config()
            self.assertNotIn('secret-fictif',path.read_text())
            self.assertIn('EMAIL_HOST=mail.test',path.read_text())

    def test_failed_test_keeps_old_settings(self):
        from django.core.management.base import CommandError
        from .management.commands import configurer_agent
        with patch.object(configurer_agent,'save_config') as save:
            with self.assertRaises(CommandError):
                self.configure([dict(type='text',text='ok')])
            save.assert_not_called()
