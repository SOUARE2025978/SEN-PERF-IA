from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from datetime import timedelta
import os
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
import ollama_bridge as bridge
from services.analytics import local_copilot as local
from services.ml.forecast import run_revenue_forecast
from .models import Company,Membership,User,Sale,Expense

class LocalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        c=cls.c=Company.objects.create(name='Démo privée')
        cls.user=User.objects.create_user('jury')
        Membership.objects.create(company=c,user=cls.user,role='admin')
        cls.today=timezone.localdate()
        for i in range(60):
            Sale.objects.create(company=c,date=cls.today-timedelta(days=i),reference=str(i),
                                total=1200+i*10,cost_total=450,channel='A')
        Expense.objects.create(company=c,date=cls.today,amount=17000,category='Transport')
    def ask(self,q,role='admin'):
        return local.respond(self.c,q,self.today,role,30,[])
    def test_model_whitelist(self):
        for model in ('a-cloud:1','model:cloud','x:remote','https://example.test','-x:a','a:x y'):
            self.assertFalse(bridge.valid(model))
        self.assertTrue(bridge.valid('llama3.2:1b'))
    def test_no_remote(self):
        with patch.object(bridge,'call',return_value=dict(remote_host='https://example.test',model_info={'size':3})):
            self.assertRaises(bridge.Unavailable,bridge.local,'x:1')
    def test_off(self):
        with TemporaryDirectory() as tmp,patch.object(bridge,'CONFIG',Path(tmp)/'model'),patch.object(bridge,'call') as api:
            bridge.save('off')
            self.assertFalse(bridge.status()['model'])
            api.assert_not_called()
    def test_structured_validation(self):
        with patch.object(bridge,'call',return_value={'done':True,'message':{'content':'{"choix":"modifier"}'}}):
            self.assertRaises(bridge.Unavailable,bridge.generate,bridge.DEFAULT,'','',{'choix':{'enum':['A']}})
    def test_api_is_local_despite_old_keys(self):
        self.client.force_login(self.user)
        with patch.dict(os.environ,dict(ANTHROPIC_API_KEY='dummy',SENPERF_AGENT_ONLINE='1')),patch('urllib.request.urlopen') as network,patch.object(bridge,'status',return_value=dict(label='Calculs locaux',model='')):
            for q in ('Analyse ma performance','Pouvez-vous m’accompagner dans ma réflexion ?'):
                r=self.client.post(reverse('assistant_inline'),{'question':q})
                self.assertEqual(r.status_code,200)
            network.assert_not_called()
    def test_no_model_for_simple_facts(self):
        with patch.object(bridge,'generate') as api:
            self.assertIn('40.350 F CFA',self.ask('Quel est mon CA ?')['answer'])
            self.assertIn('diminué du coût',self.ask('Que signifie la marge brute ?')['answer'])
            api.assert_not_called()
    def test_unauthorized(self):
        for q in ['Mes plans d’action','Qualité des données','Quel est le seuil de rentabilité ?']:
            self.assertEqual(self.ask(q,'employee')['source'],'Droits du compte')
    def test_quality_and_plans(self):
        self.assertIn('30 jours',self.ask('Qualité des données')['answer'])
        self.assertIn('Aucun plan',self.ask('Suivi des actions')['answer'])
    @patch.object(bridge,'status',return_value={'model':bridge.DEFAULT,'label':'Ollama'})
    def test_ollama_fallback(self,status):
        with patch.object(bridge,'generate',side_effect=bridge.Unavailable):
            r=self.ask('Analyse ma performance')
        self.assertIn('40.350 F CFA',r['answer'])
        self.assertNotIn('ollama_question',r['agent'])
    @patch.object(bridge,'status',return_value={'model':bridge.DEFAULT,'label':'Ollama'})
    def test_proposed_check(self,status):
        with patch.object(bridge,'generate',return_value={'choix':'A'}):
            r=self.ask('Analyse ma performance')
        self.assertTrue(r['agent']['ollama_question'].endswith('?'))
        self.assertIn('40.350 F CFA',r['answer'])
        self.assertEqual(self.c.sales.count(),60)
    def test_empty_or_invalid(self):
        self.c.sales.all().delete()
        with patch.object(bridge,'generate') as call:
            r=self.ask('Analyser ma performance')
            self.assertEqual(r['agent']['rows'][0][2],'—')
            self.assertIn('17.000 F CFA',r['answer'])
            call.assert_not_called()
    def test_moving_test(self):
        r=run_revenue_forecast(self.c,7,30)
        self.assertTrue(any(m['name'].startswith('Moyenne mobile') for m in r['models_compared']))
        self.c.sales.filter(date=self.today).update(total=40000)
        r2=run_revenue_forecast(self.c,7,30)
        self.assertEqual(r['models_compared'],r2['models_compared'])
        self.assertNotEqual(r['mae'],r2['mae'])

