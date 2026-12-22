from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.core.models import Company
from services.analytics.kpis import compute_kpis
from services.analytics.scoring import score_performance
from services.analytics.assistant_engine import answer_question
from services.analytics.llm import build_context


class QualiteDonneesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.company = Company.objects.create(name='Atelier des saveurs')
        self.today = timezone.localdate()

    def test_vente_avec_couts_partiels(self):
        s = self.company.sales.create(date=self.today,reference='V1',total=1000,cost_total=300)
        for i,cost in enumerate([300,0]):
            p = self.company.products.create(sku=f'P{i}',name=f'Produit {i}')
            s.lines.create(product=p,quantity=1,unit_price=500,unit_cost=cost)
        k = compute_kpis(self.company,self.today)
        self.assertEqual(k['quality']['cost_checks'],1)
        self.assertEqual(k['orders'],1)
        self.assertNotIn('finance',score_performance(k)['evaluated'])
        self.assertIn('Vérifiez',answer_question(self.company,'Quelle est ma marge ?',self.today)['answer'])

    def test_perimetre_synthese(self):
        self.company.sales.create(date=self.today+timedelta(days=1),reference='FUTURE',total=9999,cost_total=1950)
        self.company.sales.create(date=self.today,reference='V2',total=1400,cost_total=500,channel='Marché')
        self.company.sales.create(date=self.today-timedelta(days=90),reference='V3',total=7777,cost_total=250)
        ctx = build_context(self.company,self.today)
        self.assertEqual(ctx['canaux_de_vente_periode'],{'Marché':1400})
        quality=answer_question(self.company,'Mes données sont-elles fiables ?',self.today,role='employee')
        self.assertNotIn('coût',quality['answer'])
        self.assertIn('Marché',answer_question(self.company,'Quelles ventes par canal ?',self.today)['answer'])


class ConfirmationDiffereeTests(TestCase):
    def test_reprise_sur_le_destinataire_initial(self):
        from unittest.mock import patch
        from django.contrib.auth.models import User
        from django.core import mail
        from django.test import RequestFactory
        from .inscription import envoyer_confirmation, traiter_confirmations
        from .models import ConfirmationEnAttente
        user = User.objects.create_user('magasin',email='magasin@example.org')
        with patch('apps.core.inscription.send_mail',side_effect=OSError('SMTP indisponible')):
            self.assertFalse(envoyer_confirmation(RequestFactory().get('/'),user))
        pending = ConfirmationEnAttente.objects.get(user=user)
        self.assertEqual(pending.destinataire,user.email)
        pending.prochain_essai = timezone.now()
        pending.save()
        traiter_confirmations()
        traiter_confirmations()
        self.assertEqual(len(mail.outbox),1)
        self.assertEqual(mail.outbox[0].to,[user.email])
        self.assertFalse(ConfirmationEnAttente.objects.filter(user=user).exists())
