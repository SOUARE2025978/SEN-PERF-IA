from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth.models import User
from django.test import TestCase, RequestFactory, override_settings
from django.utils import timezone
from django.urls import reverse
from django.core.cache import cache
from .models import Company,Membership
from .inscription import envoyer_confirmation
from services.analytics.assistant_engine import answer_question


class RevisionTest(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.day=timezone.localdate()
        self.co=Company.objects.create(name='Verger SARL')
        self.user=User.objects.create_user('test',email='test@example.org')
        Membership.objects.create(user=self.user,company=self.co,role='admin')
        self.client.force_login(self.user)

    def sale(self,n,value):
        return self.co.sales.create(reference=f'V{n}',date=self.day-timedelta(days=n),total=value)

    def test_periode_unique(self):
        for n in (0,6,7,29,30,89,90,179,180,364,365):
            self.sale(n,n+100)
        for d in (7,30,90,180,365):
            response=self.client.get(reverse('dashboard'),{'jours':d,'periode':12})
            self.assertNotContains(response,'studioPeriod')
            data=response.context
            self.assertEqual(sum(i['revenue'] for i in data['monthly']),data['k']['revenue'])
            snap=self.client.get(reverse('dashboard_export',args=['json']),{'jours':d}).json()
            self.assertEqual(snap['periode_graphique'],snap['periode_indicateurs'])
            self.assertEqual(snap['ventes'],data['monthly'])

    def test_ajout_client(self):
        self.client.post(reverse('customers'),{'name':'Sunu Agro','city':'Thiès','email':'contact@example.org'})
        c=self.co.customers.get()
        self.assertTrue(c.code)
        self.assertContains(self.client.post(reverse('customers'),{'name':'Nom','code':c.code}),'Ce code existe')
        self.assertEqual(self.co.customers.count(),1)

    def test_notification_stock(self):
        p=self.co.products.create(sku='P1',name='Mangue')
        s=p.stocks.create(company=self.co,quantity=0,min_quantity=5)
        def items():
            return self.client.get(reverse('notifications')).json()['items']
        a=items()[0]
        self.assertIn('etat=rupture',a['url'])
        self.assertContains(self.client.get(a['url']),'Mangue')
        self.client.post(reverse('resolve_alert',args=[a['id']]))
        self.assertTrue(items()[0]['read'])
        s.quantity=25
        s.save()
        self.assertFalse(items())
        self.assertTrue(self.co.alerts.get(pk=a['id']).resolved)
        s.quantity=2
        s.save()
        self.assertIn('etat=risque',items()[0]['url'])

    def test_prevision_auto_et_revision(self):
        for n in range(31):
            self.sale(n,1000)
        self.client.get(reverse('dashboard'))
        first=self.co.forecasts.get()
        self.client.get(reverse('notifications'))
        self.assertEqual(self.co.forecasts.count(),1)
        self.sale(32,1800)
        self.client.get(reverse('predictions'))
        self.assertEqual(self.co.forecasts.count(),2)
        self.assertNotEqual(self.co.forecasts.latest('pk').payload['revision'],first.payload['revision'])

    def test_question_suivante(self):
        self.sale(0,1000)
        self.sale(8,5000)
        result=answer_question(self.co,'Et sur 7 jours ?',self.day,history=[{'role':'user','text':'Quel est mon CA sur 30 jours ?'}])
        self.assertEqual(result['period_days'],7)
        self.assertIn('1.000 F CFA',result['answer'])

    @patch('apps.core.inscription.send_mail',return_value=0)
    def test_email_refuse(self,mock):
        self.assertFalse(envoyer_confirmation(RequestFactory().get('/'),self.user))

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.console.EmailBackend')
    def test_mode_console(self):
        self.assertFalse(envoyer_confirmation(RequestFactory().get('/'),self.user))

    def test_rapport_periode(self):
        self.client.post(reverse('reports'),{'jours':180})
        r=self.co.reports.get()
        self.assertEqual((r.period_end-r.period_start).days,179)
        self.assertTrue(bytes(r.pdf_archive).startswith(b'%PDF'))
