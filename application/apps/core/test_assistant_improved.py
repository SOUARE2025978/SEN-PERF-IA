from datetime import date
from decimal import Decimal
from django.contrib.auth.models import User
from django.test import TestCase, Client
from apps.core.models import Company, Membership, Product, Sale, SaleLine
from services.analytics.assistant_engine import answer_question


class AssistantImprovedTests(TestCase):
    def setUp(self):
        self.a = Company.objects.create(name='Entreprise A')
        self.b = Company.objects.create(name='Entreprise B')
        self.user = User.objects.create_user('testassistant', password='MotDePasseTest!2026')
        Membership.objects.create(user=self.user, company=self.a, role='admin')
        p = Product.objects.create(company=self.b, sku='SECRET', name='Article confidentiel')
        s = Sale.objects.create(company=self.b, reference='S1', date=date.today(), total=Decimal('20000'), status='completed')
        SaleLine.objects.create(sale=s, product=p, quantity=2, unit_price=Decimal('10000'), unit_cost=Decimal('6000'))

    def test_isolation_entreprises(self):
        result = answer_question(self.a, 'Quels sont les produits les plus vendus ?', date.today())
        self.assertNotIn('Article confidentiel', result['answer'])

    def test_pas_de_ventes_ne_cree_pas_de_chiffres(self):
        result = answer_question(self.a, 'Quel est mon chiffre d’affaires ?', date.today())
        self.assertIn('0 F CFA', result['answer'])

    def test_marge_cachee_aux_employes(self):
        result = answer_question(self.a, 'Quelle est la marge ?', date.today(), role='employee')
        self.assertIn('réservées', result['answer'])

    def test_api_exige_connexion(self):
        response = Client().post('/api/assistant/reponse/', {'question': 'ventes'})
        self.assertEqual(response.status_code, 302)

    def test_page_et_api_utilisent_meme_moteur(self):
        c = Client()
        c.force_login(self.user)
        response = c.post('/assistant/', {'question':'Quels produits sont les plus vendus ?'})
        self.assertEqual(response.status_code, 200)
        api = c.post('/api/assistant/reponse/', {'question':'Quels produits sont les plus vendus ?'})
        self.assertEqual(api.status_code, 200)
        self.assertIn('Aucune ligne de vente', api.json()['answer'])
