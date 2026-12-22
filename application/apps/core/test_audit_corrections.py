"""Tests de non-régression des corrections issues de l'audit."""
from datetime import timedelta
from decimal import Decimal
from io import BytesIO

from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.core.models import Company, Customer, Expense, Membership, Product, Sale, SaleLine, Stock, StockMovement
from apps.core.importing import run_import
from services.analytics.assistant_engine import answer_question
from services.operations import cancel_sale, record_sale


def make_company(name='Boutique', role='admin', username='chef', email=None):
    company = Company.objects.create(name=name)
    user = User.objects.create_user(username, email or f'{username}@example.com', 'MotDePasse-Solide-42')
    Membership.objects.create(user=user, company=company, role=role)
    return company, user


class DroitsEmployeTests(TestCase):
    def setUp(self):
        cache.clear()
        self.co, self.admin = make_company()
        self.emp = User.objects.create_user('emp', 'emp@example.com', 'x' * 12)
        Membership.objects.create(user=self.emp, company=self.co, role='employee')
        self.client.force_login(self.emp)

    def test_pages_reservees_renvoient_403_integre(self):
        for name in ('customers', 'anomalies', 'recommendations', 'simulator', 'reports', 'diagnostic'):
            r = self.client.get(reverse(name))
            self.assertEqual(r.status_code, 403, name)
            self.assertContains(r, 'Accès non autorisé', status_code=403)

    def test_api_recommandations_refusee(self):
        self.assertEqual(self.client.get('/api/recommendations/').status_code, 403)

    def test_menu_masque_les_pages_interdites(self):
        html = self.client.get(reverse('dashboard')).content.decode()
        for url in ('/analyses/clients/', '/anomalies/', '/recommandations/', '/simulateur/', '/rapports/'):
            self.assertNotIn('href="%s"' % url, html)

    def test_marge_masquee(self):
        self.assertNotContains(self.client.get(reverse('sales')), '<span>Marge</span>')
        self.assertNotContains(self.client.get(reverse('sales_ledger')), 'Marge brute')


class ConnexionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.co, self.user = make_company(username='alice')

    def test_verrou_apres_echecs(self):
        for _ in range(5):
            self.client.post(reverse('login'), {'username': 'alice', 'password': 'faux'})
        r = self.client.post(reverse('login'), {'username': 'alice', 'password': 'MotDePasse-Solide-42'})
        self.assertEqual(r.status_code, 429)
        self.assertFalse('_auth_user_id' in self.client.session)

    def test_succes_remet_le_compteur_a_zero(self):
        for _ in range(3):
            self.client.post(reverse('login'), {'username': 'alice', 'password': 'faux'})
        r = self.client.post(reverse('login'), {'username': 'alice', 'password': 'MotDePasse-Solide-42'})
        self.assertEqual(r.status_code, 302)

    def test_x_forwarded_for_ignore_par_defaut(self):
        for i in range(5):
            self.client.post(reverse('login'), {'username': 'alice', 'password': 'faux'}, HTTP_X_FORWARDED_FOR=f'10.0.0.{i}')
        r = self.client.post(reverse('login'), {'username': 'alice', 'password': 'MotDePasse-Solide-42'}, HTTP_X_FORWARDED_FOR='10.9.9.9')
        self.assertEqual(r.status_code, 429)


class VentesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.co, self.admin = make_company()
        self.client.force_login(self.admin)
        self.p = Product.objects.create(company=self.co, sku='RIZ', name='Riz', sale_price=500, cost_price=300)
        Stock.objects.create(company=self.co, product=self.p, quantity=10, min_quantity=2)

    def _vente(self, ref='V1', qty=4):
        return record_sale(self.co, {'reference': ref, 'date': timezone.localdate(), 'customer': None, 'channel': 'Boutique'},
                           [{'product': self.p, 'quantity': qty, 'unit_price': Decimal('500')}])

    def test_annulation_restaure_le_stock(self):
        sale = self._vente()
        self.assertEqual(Stock.objects.get(product=self.p).quantity, 6)
        self.client.post(reverse('sale_cancel', args=[sale.pk]))
        sale.refresh_from_db()
        self.assertEqual(sale.status, 'cancelled')
        self.assertEqual(Stock.objects.get(product=self.p).quantity, 10)
        self.client.post(reverse('sale_cancel', args=[sale.pk]))  # idempotent
        self.assertEqual(Stock.objects.get(product=self.p).quantity, 10)

    def test_annulation_autre_entreprise_impossible(self):
        other, _ = make_company('Autre', username='autre')
        p2 = Product.objects.create(company=other, sku='X', name='X', sale_price=1)
        Stock.objects.create(company=other, product=p2, quantity=5)
        s = record_sale(other, {'reference': 'V9', 'date': timezone.localdate(), 'customer': None, 'channel': 'Boutique'},
                        [{'product': p2, 'quantity': 1, 'unit_price': Decimal('1')}])
        self.client.post(reverse('sale_cancel', args=[s.pk]))
        s.refresh_from_db()
        self.assertEqual(s.status, 'completed')
        self.assertEqual(Stock.objects.get(product=p2).quantity, 4)

    def test_modifier_produit(self):
        r = self.client.post(reverse('product_edit', args=[self.p.pk]), {'sku': 'RIZ', 'name': 'Riz parfumé', 'sale_price': '600', 'cost_price': '350', 'category': ''})
        self.assertEqual(r.status_code, 302)
        self.p.refresh_from_db()
        self.assertEqual(self.p.name, 'Riz parfumé')
        self.assertEqual(Stock.objects.get(product=self.p).quantity, 10)

    def test_objectif_parametre_invalide_donne_404(self):
        self.assertEqual(self.client.get(reverse('objectives'), {'modifier': 'abc'}).status_code, 404)


class ImportTests(TestCase):
    def setUp(self):
        cache.clear()
        self.co, self.admin = make_company()

    def _file(self, name, content):
        return SimpleUploadedFile(name, content if isinstance(content, bytes) else content.encode('utf-8'))

    def test_cp1252_accepte(self):
        data = 'Référence produit;Nom;Prix de vente;Coût d’achat\nP1;Thé à la menthe;1000;700\n'.replace('’', "'").encode('cp1252')
        job = run_import(self.co, self.admin, 'products', self._file('p.csv', data))
        self.assertEqual(job.rows_valid, 1)
        self.assertEqual(Product.objects.get(company=self.co, sku='P1').name, 'Thé à la menthe')

    def test_lignes_identiques_conservees_et_reimport_idempotent(self):
        Product.objects.create(company=self.co, sku='P1', name='P', sale_price=100)
        Customer.objects.create(company=self.co, code='C1', name='Client')
        csv = 'Référence de vente;Date de vente;Code client;Référence produit;Quantité;Prix unitaire\nV1;2026-01-05;C1;P1;1;100\nV1;2026-01-05;C1;P1;1;100\n'
        run_import(self.co, self.admin, 'sales', self._file('v.csv', csv))
        self.assertEqual(SaleLine.objects.filter(sale__company=self.co).count(), 2)
        job = run_import(self.co, self.admin, 'sales', self._file('v.csv', csv))
        self.assertEqual(SaleLine.objects.filter(sale__company=self.co).count(), 2)
        self.assertEqual(job.duplicates, 2)

    def test_modeles_francais_acceptes(self):
        import pathlib
        base = pathlib.Path(__file__).resolve().parents[3] / 'modeles_import'
        for kind, name in (('products', '01_produits.csv'), ('customers', '02_clients.csv')):
            body=(base / name).read_bytes()
            self.assertEqual(len(body.splitlines()),1)
            if kind=='customers':body+=b'CLI-001;Client test;;;Dakar\r\n'
            if kind=='products':
                body+=b'PROD-001;Riz;15000;12000;Alimentation;sac\r\n'
            job = run_import(self.co, self.admin, kind, SimpleUploadedFile(name,body))
            self.assertEqual(job.rows_valid, 1, name)
        job = run_import(self.co, self.admin, 'sales', SimpleUploadedFile('03_ventes.csv', (base / '03_ventes.csv').read_bytes()+b'V-0001;2026-01-15;CLI-001;PROD-001;2;15000;12000;Boutique\r\n'))
        self.assertEqual(job.rows_valid, 1)


class AnalysesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.co, self.admin = make_company()
        self.client.force_login(self.admin)

    def test_entreprise_vide_sans_alerte_trompeuse(self):
        from services.analytics.kpis import compute_kpis
        from services.analytics.recommendations import refresh_recommendations
        refresh_recommendations(self.co, compute_kpis(self.co, timezone.localdate()))
        titles = list(self.co.recommendations.values_list('title', flat=True))
        self.assertFalse(any('marge' in t.lower() for t in titles))

    def test_assistant_ca_et_classement_sur_periode(self):
        self.assertNotIn('classement', answer_question(self.co, 'Ça va ?', timezone.localdate()).get('answer', '').lower())

    def test_prevision_avec_fermeture_du_dimanche(self):
        from services.ml.forecast import run_revenue_forecast
        p = Product.objects.create(company=self.co, sku='A', name='A', sale_price=100)
        Stock.objects.create(company=self.co, product=p, quantity=10000)
        today = timezone.localdate()
        for i in range(60, 0, -1):
            day = today - timedelta(days=i)
            if day.weekday() == 6:
                continue
            record_sale(self.co, {'reference': f'V{i}', 'date': day, 'customer': None, 'channel': 'Boutique'},
                        [{'product': p, 'quantity': 3, 'unit_price': Decimal('100')}])
        result = run_revenue_forecast(self.co, 14)
        self.assertNotIn('error', result)


class PagesErreurTests(TestCase):
    def test_404_integre(self):
        r = self.client.get('/page-qui-n-existe-pas/')
        self.assertContains(r, 'Page introuvable', status_code=404)

    def test_ancienne_demonstration_absente(self):
        r = self.client.get('/donnees-demo/')
        self.assertEqual(r.status_code, 404)


class ImportFichiersReelsTests(TestCase):
    """Les fichiers réels n'ont pas les en-têtes exacts du modèle : ils doivent être reconnus."""
    def setUp(self):
        cache.clear()
        self.co, self.admin = make_company()

    def _up(self, name, text):
        return SimpleUploadedFile(name, text.encode('utf-8'))

    def test_en_tetes_usuels_reconnus(self):
        produits = 'reference;designation;categorie;fournisseur;cout_unitaire;prix_vente;stock_minimum\nPRD-1;Riz brisé 5 kg;Alimentation;X;4200;5550;35\n'
        job = run_import(self.co, self.admin, 'products', self._up('produits.csv', produits))
        self.assertEqual(job.rows_valid, 1)
        p = Product.objects.get(company=self.co, sku='PRD-1')
        self.assertEqual((p.name, p.sale_price, p.cost_price), ('Riz brisé 5 kg', Decimal('5550'), Decimal('4200')))
        clients = 'code;nom;type_client;ville;date_inscription\nCLI-1;Mamadou;Particulier;Thiès;2023-10-06\n'
        self.assertEqual(run_import(self.co, self.admin, 'customers', self._up('clients.csv', clients)).rows_valid, 1)

    def test_ventes_detaillees_sans_client(self):
        Product.objects.create(company=self.co, sku='PRD-1', name='Riz', sale_price=100, cost_price=60)
        details = 'numero;date_vente;agence;reference;quantite;prix_unitaire;cout_unitaire;montant\nVTE-1;2024-01-01;D;PRD-1;3;100;60;300\nVTE-1;2024-01-01;D;PRD-1;1;110;60;110\n'
        job = run_import(self.co, self.admin, 'sales', self._up('ventes_details.csv', details))
        self.assertEqual(job.rows_valid, 2)
        sale = Sale.objects.get(company=self.co, reference='VTE-1')
        self.assertIsNone(sale.customer)
        self.assertEqual(sale.total, Decimal('410'))
        self.assertEqual(job.details['periode'], ['2024-01-01', '2024-01-01'])

class ComptePageTests(TestCase):
    def test_entete_nom_complet_et_role(self):
        co, user = make_company(role='manager', username='aminata')
        user.first_name, user.last_name = 'Aminata', 'Sow'
        user.save()
        self.client.force_login(user)
        html = self.client.get(reverse('mon_profil')).content.decode()
        self.assertIn('<h1>Aminata Sow</h1>', html)
        self.assertIn('<p>Manager</p>', html)
        self.assertNotIn('<h1>Votre compte</h1>', html)


class ImportStockEtDepensesTests(TestCase):
    """L'application doit tenir compte de TOUTES les données importées : stocks et dépenses comprises."""
    def setUp(self):
        cache.clear()
        self.co, self.admin = make_company()
        for sku, name in (('PRD-1', 'Riz'), ('PRD-2', 'Huile')):
            Product.objects.create(company=self.co, sku=sku, name=name, sale_price=100, cost_price=60)

    def _up(self, text, name='f.csv'):
        return SimpleUploadedFile(name, text.encode('utf-8'))

    STOCK = ('agence_id;agence;produit_id;reference;designation;stock_minimum;stock_disponible\n'
             '1;A;1;PRD-1;Riz;35;76\n2;B;1;PRD-1;Riz;30;10\n3;C;1;PRD-1;Riz;5;0\n1;A;2;PRD-2;Huile;20;3\n')

    def test_stock_multi_agences_additionne_par_produit(self):
        job = run_import(self.co, self.admin, 'stock', self._up(self.STOCK))
        self.assertEqual((job.rows_valid, job.details['rejected']), (4, 0))
        riz = Stock.objects.get(company=self.co, product__sku='PRD-1')
        self.assertEqual((riz.quantity, riz.min_quantity), (86, 70))
        self.assertEqual(Stock.objects.get(company=self.co, product__sku='PRD-2').quantity, 3)

    def test_stock_reimporte_ne_double_pas_et_trace_les_ajustements(self):
        run_import(self.co, self.admin, 'stock', self._up(self.STOCK))
        run_import(self.co, self.admin, 'stock', self._up(self.STOCK))
        self.assertEqual(Stock.objects.get(company=self.co, product__sku='PRD-1').quantity, 86)
        self.assertEqual(StockMovement.objects.filter(company=self.co, product__sku='PRD-1', movement_type='adjustment').count(), 1)

    def test_stock_produit_inconnu_refuse_et_quantite_negative_refusee(self):
        job = run_import(self.co, self.admin, 'stock', self._up('reference;stock_disponible\nXXX;5\nPRD-1;-2\nPRD-2;4\n'))
        self.assertEqual((job.rows_valid, job.details['rejected']), (1, 2))

    def test_depenses_importees_et_idempotentes(self):
        csv = ('date_depense;agence;nature;libelle;montant\n2024-01-01;A;Loyer;Loyer 2024-01;170000\n'
               '2024-01-01;A;Salaires;Salaires 2024-01;480000\n')
        job = run_import(self.co, self.admin, 'expenses', self._up(csv))
        self.assertEqual(job.rows_valid, 2)
        self.assertEqual(job.details['periode'], ['2024-01-01', '2024-01-01'])
        again = run_import(self.co, self.admin, 'expenses', self._up(csv))
        self.assertEqual((again.rows_valid, again.duplicates), (0, 2))
        self.assertEqual(Expense.objects.filter(company=self.co).count(), 2)
        self.assertEqual(Expense.objects.get(company=self.co, category='Loyer').amount, Decimal('170000'))

    def test_depense_a_montant_nul_refusee(self):
        job = run_import(self.co, self.admin, 'expenses', self._up('date;nature;montant\n2024-01-01;Loyer;0\n'))
        self.assertEqual((job.rows_valid, job.details['rejected']), (0, 1))

    def test_analyses_recalculees_apres_import(self):
        with self.captureOnCommitCallbacks(execute=True):
            run_import(self.co, self.admin, 'stock', self._up(self.STOCK))
        from apps.core.models import Recommendation
        self.assertTrue(Recommendation.objects.filter(company=self.co).exists())

class ImportClientsDesVentesTests(TestCase):
    def setUp(self):
        cache.clear()
        self.co, self.admin = make_company()
        Product.objects.create(company=self.co, sku='P1', name='Riz', sale_price=100, cost_price=60)
        Customer.objects.create(company=self.co, code='C1', name='Awa')
        details = 'numero;date_vente;reference;quantite;prix_unitaire\nV1;2024-01-01;P1;2;100\nV2;2024-01-02;P1;1;100\n'
        run_import(self.co, self.admin, 'sales', SimpleUploadedFile('d.csv', details.encode()))

    def test_rattache_les_clients_aux_ventes_existantes(self):
        csv = 'numero;date_vente;client;total_ht\nV1;2024-01-01;C1;200\nV9;2024-01-01;C1;1\nV2;2024-01-02;ZZ;1\n'
        job = run_import(self.co, self.admin, 'sale_customers', SimpleUploadedFile('v.csv', csv.encode()))
        self.assertEqual((job.rows_valid, job.details['rejected']), (1, 2))
        self.assertEqual(Sale.objects.get(company=self.co, reference='V1').customer.code, 'C1')
        again = run_import(self.co, self.admin, 'sale_customers', SimpleUploadedFile('v.csv', csv.encode()))
        self.assertEqual((again.rows_valid, again.duplicates), (0, 1))
