import json
import os
from datetime import date
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from services.analytics import llm
from services.analytics.assistant_engine import answer_question

from .models import Company, Customer, Expense, Membership, Product, Sale, SaleLine, Stock

AUJOURDHUI = date(2026, 12, 5)


class AssistantIATests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('chef', password='MotDePasse-Solide-42')
        self.co = Company.objects.create(name='Boutique IA', size='SARL')
        Membership.objects.create(user=self.user, company=self.co, role='admin')
        p = Product.objects.create(company=self.co, sku='P1', name='Mil', sale_price=500, cost_price=300)
        Stock.objects.create(company=self.co, product=p, quantity=2, min_quantity=5)
        c = Customer.objects.create(company=self.co, code='C1', name='Awa')
        s = Sale.objects.create(company=self.co, customer=c, reference='V1', date=date(2026, 11, 20), total=1000, cost_total=600)
        SaleLine.objects.create(sale=s, product=p, quantity=2, unit_price=500, unit_cost=300)
        Expense.objects.create(company=self.co, date=date(2026, 11, 22), category='Transport', label='Camion', amount=250)

    def test_contexte_factuel_et_serialisable(self):
        ctx = llm.build_context(self.co, AUJOURDHUI)
        json.dumps(ctx)
        self.assertEqual(ctx['entreprise']['statut_juridique'], 'SARL')
        self.assertEqual(ctx['top_produits_periode'][0]['produit'], 'Mil')
        self.assertEqual(ctx['stocks_au_seuil'][0]['produit'], 'Mil')
        self.assertIn('depenses_periode_par_categorie', ctx)

    def test_contexte_sans_finances_pour_un_employe(self):
        ctx = llm.build_context(self.co, AUJOURDHUI, include_finance=False)
        self.assertNotIn('depenses_periode_par_categorie', ctx)
        self.assertNotIn('marge', ctx['top_produits_periode'][0])
        self.assertNotIn('depenses', ctx['indicateurs_periode'])

    def test_question_libre_envoyee_a_l_ia_quand_elle_est_configuree(self):
        with mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'cle-test'}), \
                mock.patch.object(llm, 'ask', return_value='Voici un conseil.') as ask:
            r = answer_question(self.co, 'Que penses-tu de ma stratégie de prix ?', AUJOURDHUI)
        self.assertEqual(r['answer'], 'Voici un conseil.')
        self.assertEqual(r['mode'], 'assistant IA')
        ask.assert_called_once()

    def test_question_reconnue_reste_calculee_localement(self):
        with mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'cle-test'}), \
                mock.patch.object(llm, 'ask', return_value='ne doit pas servir') as ask:
            r = answer_question(self.co, 'Quel est mon chiffre d’affaires du 01/11/2026 au 30/11/2026 ?', AUJOURDHUI)
        ask.assert_not_called()
        self.assertEqual(r['mode'], 'analyse locale')
        self.assertIn('1.000 F CFA', r['answer'])

    def test_sans_cle_la_reponse_locale_est_conservee(self):
        with mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': ''}):
            r = answer_question(self.co, 'Que penses-tu de ma stratégie de prix ?', AUJOURDHUI)
        self.assertEqual(r['mode'], 'analyse locale')
        self.assertNotIn('unmatched', r)

    def test_echec_de_l_ia_retombe_sur_la_reponse_locale(self):
        with mock.patch.dict(os.environ, {'ANTHROPIC_API_KEY': 'cle-test'}), mock.patch.object(llm, 'ask', return_value=None):
            r = answer_question(self.co, 'Que penses-tu de ma stratégie de prix ?', AUJOURDHUI)
        self.assertEqual(r['mode'], 'analyse locale')

    def test_historique_nettoye(self):
        h = [{'role': 'assistant', 'text': 'x'}, {'role': 'user', 'text': 'a'}, {'role': 'user', 'text': 'b'},
             {'role': 'assistant', 'text': 'c'}, {'role': 'hack', 'text': 'd'}, 'n’importe quoi']
        out = llm._clean_history(h)
        self.assertEqual([m['role'] for m in out], ['user', 'assistant'])

    def test_vue_inline_accepte_un_historique_invalide(self):
        self.client.force_login(self.user)
        r = self.client.post(reverse('assistant_inline'), {'question': 'Mon chiffre d’affaires ce mois-ci ?', 'historique': '{pas du json'})
        self.assertEqual(r.status_code, 200)
