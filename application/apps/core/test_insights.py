"""Contrôles des comparaisons graphiques et de l'assistant progressif."""
from datetime import timedelta
from unittest.mock import patch
from django.test import TestCase
from django.utils import timezone
import ollama_bridge
from services.analytics import agent, dashboard
from services.analytics.figures import income_lines
from services.analytics.kpis import compute_kpis
from .models import Company, Sale, Expense, Membership, User, ChatTurn


class InsightsTest(TestCase):
    endpoint = '/api/assistant/reponse/'

    def setUp(self):
        self.today = timezone.localdate()
        self.company = Company.objects.create(name='Test de calcul')
        for shift, total, cost, expense in [(0, 1000, 600, 500), (30, 2000, 1000, 300)]:
            date = self.today - timedelta(days=shift)
            Sale.objects.create(company=self.company, reference=str(shift), date=date,
                                total=total, cost_total=cost)
            Expense.objects.create(company=self.company, date=date, category='Transport',
                                   label='Facture', amount=expense)

    def ask(self, question, history=None, role='admin'):
        return agent.run(self.company, question, self.today, role, 30, history or [], local_only=True)

    def test_income_change(self):
        brief = self.ask('Pourquoi mon résultat a-t-il baissé ?')['agent']['brief']
        self.assertEqual([r['amount'] for r in brief['entries']], [-500, -100, -200])
        self.assertIn('75,0 %', brief['detail'])

    def test_revenue_change(self):
        brief = self.ask('Pourquoi le chiffre d’affaires évolue-t-il ?')['agent']['brief']
        self.assertEqual([r['amount'] for r in brief['entries']], [0, -1000])

    def test_aligned_intervals(self):
        for days in (7, 30, 90, 180, 365):
            k = compute_kpis(self.company, self.today, days)
            _, step, rows = dashboard.intervals(self.company, self.today, days, k)
            self.assertEqual(sum(r['span'] for r in rows), days)
            self.assertLessEqual(rows[-1]['span'], step)
            self.assertEqual(sum(r['revenue'] for r in rows), k['revenue'])
            self.assertEqual(sum(r['prior'] for r in rows), 2000 if days == 30 else 0)

    def test_negative_income_lines(self):
        lines = income_lines(compute_kpis(self.company, self.today, 30))
        self.assertEqual([r['value'] for r in lines], [1000, -600, 400, -500, -100])
        self.assertEqual(lines[-1]['left'], 0)
        self.assertGreater(lines[-1]['zero'], 0)

    def test_what_if(self):
        for name, expected in [('les prix', 0), ('les coûts unitaires', -160), ('les volumes', -60)]:
            r = self.ask(f'Et si {name} augmentent de 10 % ?')['agent']
            self.assertEqual(r['rows'][-1][2], f'{expected} F CFA')
        follow = self.ask('Et à 5 % ?', [{'role':'assistant','agent':r}])['agent']
        self.assertEqual(follow['rows'][-1][2], '-80 F CFA')
        self.assertEqual(self.company.sales.get(date=self.today).total, 1000)

    def test_incomplete_finances(self):
        self.company.expenses.all().delete()
        self.assertEqual(income_lines(compute_kpis(self.company, self.today, 30)), [])
        self.assertIn('Simulation suspendue', self.ask('Si les prix augmentent de 10 % ?')['answer'])

    def test_scope(self):
        q = 'Si les prix augmentent de 10 %'
        self.assertIn('accès', self.ask(q, role='employee')['answer'])
        self.assertIn('toutes les ventes', self.ask(q+' uniquement au comptoir')['answer'])

    def login(self, name):
        user = User.objects.create_user(name)
        Membership.objects.create(company=self.company, user=user, role='admin')
        self.client.force_login(user)

    @patch.object(ollama_bridge, 'status', return_value={'model':'qwen2.5:3b','label':'Ollama local'})
    @patch.object(ollama_bridge, 'generate', return_value={'choix':'A','piste':'Une remise pourrait réduire la marge brute.',
        'methode':'Comparer les factures et les tarifs en vigueur.'})
    def test_guide_persisted_once(self, generate, status):
        self.login('alpha')
        msg = self.client.post(self.endpoint, {'question':'Analyser ma performance','progressive':'1'}).json()['messages'][-1]
        self.assertTrue(msg['agent']['pending_guide'])
        generate.assert_not_called()
        for _ in range(2):
            reply = self.client.post(self.endpoint, {'enrich':msg['turn_id']}).json()['message_data']
            self.assertEqual(msg['agent']['brief'], reply['agent']['brief'])
            self.assertIn('field_check', reply['agent'])
            self.assertFalse(reply['agent'].get('pending_guide'))
        self.assertEqual(generate.call_count, 1)
        self.assertEqual(ChatTurn.objects.count(), 1)
        self.login('beta')
        self.assertEqual(self.client.post(self.endpoint, {'enrich':msg['turn_id']}).status_code, 404)

    def test_expenses_explain_expenses(self):
        brief = self.ask('Analyse mes dépenses et identifie les postes à contrôler.')['agent']['brief']
        self.assertTrue(brief['expense'])
        self.assertEqual(brief['entries'][0]['amount'], 200)
        self.assertEqual(brief['entries'][0]['label'], 'Transport')
