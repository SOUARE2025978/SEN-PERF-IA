from datetime import date, timedelta
from io import BytesIO

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from PIL import Image

from apps.core.models import Company, Customer, Membership, Product, Report, Sale, Stock, UserPreference
from services.analytics.assistant_engine import answer_question
from services.analytics.question_period import question_period
from services.ml.forecast import run_revenue_forecast


class CoherencePilotageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.company = Company.objects.create(name='Épicerie du quartier')
        self.user = User.objects.create_user('compte_controle')
        Membership.objects.create(company=self.company, user=self.user, role='admin')
        self.client.force_login(self.user)
        self.today = timezone.localdate()

    def sale(self, days_ago, amount, **fields):
        return Sale.objects.create(
            company=self.company, date=self.today - timedelta(days=days_ago),
            reference=f'V-{self.company.sales.count() + 1}', total=amount, **fields,
        )

    def export(self, fmt):
        return self.client.get(reverse('dashboard_export', args=[fmt]), {'jours': 7, 'periode': 3})

    def test_assistant_inline_garde_la_periode_du_tableau(self):
        self.sale(1, 3000)
        self.sale(15, 8000)
        endpoint = reverse('assistant_inline')
        current = self.client.post(endpoint, {'question': 'Quel est mon chiffre d’affaires ?', 'jours': '7'}).json()
        self.assertEqual(current['period_days'], 7)
        self.assertIn('3.000 F CFA', current['answer'])
        explicit = self.client.post(endpoint, {'question': 'CA sur les 30 derniers jours', 'jours': '7'}).json()
        self.assertEqual(explicit['period_days'], 30)
        self.assertIn('11.000 F CFA', explicit['answer'])

    def test_classement_respecte_mes_trois_meilleurs_clients(self):
        for i in range(1, 7):
            customer = Customer.objects.create(company=self.company, code=f'C{i}', name=f'Acheteur {i}')
            self.sale(0, i * 100, customer=customer)
        result = answer_question(self.company, 'Mes 3 meilleurs clients ce mois-ci ?', self.today)
        for rank in (6, 5, 4):
            self.assertIn(f'Acheteur {rank}', result['answer'])
        self.assertNotIn('Acheteur 3', result['answer'])

    def test_depuis_et_trimestres_civils(self):
        today = date(2026, 11, 26)
        cases = (
            ('ca depuis le 15/11/2026', (date(2026, 11, 15), today)),
            ('ca depuis septembre 2026', (date(2026, 9, 1), today)),
            ('ca ce trimestre', (date(2026, 10, 1), today)),
            ('ca le trimestre dernier', (date(2026, 7, 1), date(2026, 9, 30))),
            ('ca il y a 5 jours', (date(2026, 11, 21), date(2026, 11, 21))),
        )
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertEqual(question_period(query, today), expected)
        with self.assertRaises(ValueError):
            question_period('ca du 03/09/2026 au', today)

    def test_ca_et_depenses_dans_la_meme_question(self):
        self.sale(0, 7500, cost_total=2000)
        self.company.expenses.create(date=self.today, category='Transport', amount=1250)
        answer = answer_question(self.company, 'Quel est mon CA et quelles sont mes dépenses ?', self.today)
        self.assertIn('7.500 F CFA', answer['answer'])
        self.assertIn('1.250 F CFA', answer['answer'])

    def test_resultat_avec_depense_et_aucune_vente(self):
        self.company.expenses.create(date=self.today, category='Livraison', amount=850)
        result = answer_question(self.company, 'Quel est mon résultat ?', self.today)
        self.assertIn('-850 F CFA', result['answer'])

    def test_score_detaille_reprend_les_sept_jours(self):
        self.sale(1, 1000, cost_total=100)
        self.sale(15, 16000, cost_total=15000)
        board = self.client.get(reverse('dashboard'), {'jours': 7})
        detail = self.client.get(reverse('scores'), {'jours': 7})
        self.assertEqual(detail.context['score']['global_score'], board.context['score']['global_score'])
        self.assertContains(board, reverse('scores') + '?jours=7')

    def test_trois_etats_export_stock_inconnu_nul_et_positif(self):
        def stock():
            data = self.export('json').json()
            return next(value for label, value, _ in data['indicateurs'] if label == 'Stock disponible')

        self.assertIsNone(stock())
        product = Product.objects.create(company=self.company, name='Riz', sku='R')
        inventory = Stock.objects.create(company=self.company, product=product, quantity=0)
        cache.clear()
        self.assertEqual(stock(), 0)
        inventory.quantity = 6
        inventory.save()
        cache.clear()
        self.assertEqual(stock(), 6)

    def test_export_html_et_excel_expliquent_les_periodes(self):
        page = self.export('html')
        self.assertContains(page, '7 jours')
        self.assertNotContains(page, 'None')
        self.assertContains(page, 'Inventaire à renseigner')
        with BytesIO(self.export('xlsx').content) as stream:
            book = load_workbook(stream, read_only=True)
            self.assertIn('Périmètre', book.sheetnames)
            values = dict(book['Périmètre'].values)
            self.assertEqual(values['Entreprise'], self.company.name)
            self.assertIn('7 jours', values['Période des indicateurs'])
            self.assertEqual(values['Période des indicateurs'], values['Période du graphique'])
            book.close()

    def test_couleur_des_documents_issue_du_compte(self):
        UserPreference.objects.create(user=self.user, configuration={'tonalite': 'libre', 'colors': {'libre': '#67274C'}})
        self.assertContains(self.export('html'), '#67274c')
        with BytesIO(self.export('xlsx').content) as stream:
            book = load_workbook(stream)
            self.assertTrue(book['Indicateurs']['A1'].fill.fgColor.rgb.endswith('67274C'))
            book.close()
        with Image.open(BytesIO(self.export('png').content)) as image:
            self.assertEqual(image.getpixel((10, 10)), (103, 39, 76))

    def test_repartition_inclut_les_categories_apres_la_huitieme(self):
        sale = self.sale(0, 550)
        for i in range(1, 11):
            category = self.company.categories.create(name=f'Catégorie {i}')
            product = self.company.products.create(name=str(i), sku=f'R{i}', category=category)
            sale.lines.create(product=product, quantity=1, unit_price=i * 10, unit_cost=0)
        rows = self.export('json').json()['categories']
        self.assertEqual(len(rows), 9)
        self.assertEqual(rows[-1], {'name': 'Autres catégories (2)', 'value': 30})
        self.assertEqual(sum(row['value'] for row in rows), 550)

    def test_rapport_indisponible_et_pdf_archive(self):
        self.client.post(reverse('reports'))
        report = self.company.reports.get()
        self.assertIn('Score non évalué', report.summary)
        url = reverse('report_download', args=[report.pk])
        initial = self.client.get(url).content
        self.sale(1, 42000)
        self.assertEqual(self.client.get(url).content, initial)
        self.client.post(reverse('reports'))
        next_report = self.company.reports.latest('pk')
        self.assertNotEqual(self.client.get(reverse('report_download', args=[next_report.pk])).content, initial)
        self.assertIn('42.000 F CFA', next_report.summary)

    def test_ancien_rapport_sans_archive_reste_ouvrable(self):
        report = Report.objects.create(company=self.company, period_start=self.today - timedelta(days=29),
                                       period_end=self.today, title='Ancien rapport', summary='Résumé à la création')
        self.assertContains(self.client.get(reverse('reports')), 'PDF reconstitué')
        self.assertTrue(self.client.get(reverse('report_download', args=[report.pk])).content.startswith(b'%PDF'))

    def test_horizon_futur_ne_commence_pas_avant_demain(self):
        for days_ago in range(3, 38):
            self.sale(days_ago, 1500)
        seven = run_revenue_forecast(self.company, 7)
        self.assertTrue(seven['ok'])
        self.assertEqual(seven['future_dates'][0], (self.today + timedelta(days=1)).isoformat())
        self.assertEqual(seven['future_dates'][-1], (self.today + timedelta(days=7)).isoformat())
        self.assertIsNone(seven['estimated_change'])

    def test_projection_90_jours_ne_compare_pas_a_30_jours(self):
        for days_ago in range(30):
            self.sale(days_ago, 1000)
        result = run_revenue_forecast(self.company, 90)
        self.assertTrue(result['ok'])
        self.assertAlmostEqual(result['projected_total'], 90000)
        self.assertIsNone(result['estimated_change'])
        short = run_revenue_forecast(self.company, 7)
        self.assertEqual(short['estimated_change'], 0)

    def test_historique_irregulier_puis_trente_jours_consecutifs(self):
        self.sale(151, 40000)
        for days_ago in range(29):
            self.sale(days_ago, 1000)
        self.assertFalse(run_revenue_forecast(self.company, 7)['ok'])
        self.sale(29, 1000)
        result = run_revenue_forecast(self.company, 7)
        self.assertTrue(result['ok'])
        self.assertEqual(result['training_points'], 30)
        self.assertEqual(result['projected_total'], 7000)

    def test_prevision_conserve_le_calcul_a_l_actualisation(self):
        for days_ago in range(30):
            self.sale(days_ago, 1000)
        url = reverse('predictions')
        self.assertContains(self.client.get(url), 'value="revenue"')
        response = self.client.post(url, {'indicator': 'revenue', 'horizon': '7'})
        self.assertTrue(self.company.forecasts.filter(horizon=30).exists())
        forecast = self.company.forecasts.get(horizon=7)
        self.assertRedirects(response, f'{url}?calcul={forecast.pk}')
        for page_url in (url, response.url):
            page = self.client.get(page_url)
            self.assertEqual(page.context['selected'], forecast)
            self.assertEqual(len(page.context['projection_rows']), 7)
        self.assertEqual(self.company.forecasts.count(), 2)
        self.assertEqual(self.client.get(url, {'calcul': 'inconnu'}).status_code, 404)

    def test_api_indicateurs_et_horizon(self):
        self.client.raise_request_exception = False
        self.sale(1, 3000)
        self.sale(15, 8000)
        response = self.client.get(reverse('api_kpis'), {'jours': 7})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['revenue'], 3000)
        api = reverse('api_prediction')
        self.assertEqual(self.client.post(api, {'horizon': 'inconnu'}).status_code, 400)
        self.assertEqual(self.client.post(api, {'horizon': '30'}).status_code, 422)

    def test_droits_de_consultation_pour_un_employe(self):
        self.company.memberships.filter(user=self.user).update(role='employee')
        response = self.client.get(reverse('api_kpis'))
        self.assertEqual(response.status_code, 200)
        self.assertIn('orders', response.json())
        self.assertNotIn('expenses', response.json())
        self.assertNotIn('margin', response.json())
        self.assertEqual(self.client.post(reverse('api_prediction'), {'horizon': 7}).status_code, 403)
        self.assertNotContains(self.client.get(reverse('predictions')), 'Lancer la prévision')
