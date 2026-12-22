from datetime import timedelta
from decimal import Decimal
import json
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .importing import run_import
from .models import Category, Company, Customer, Expense, Membership, Product, Stock


class ParcoursGestionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('gestion-test')
        cls.co = Company.objects.create(name='Commerce de contrôle')
        Membership.objects.create(company=cls.co, user=cls.user, role='admin')
        cls.p = Product.objects.create(company=cls.co, sku='REF-P77', name='Riz local')
        cls.c = Customer.objects.create(company=cls.co, code='CL-Y', name='Client témoin')

    def setUp(self):
        self.client.force_login(self.user)

    def test_stock_refuse_garde_saisie_et_inventaire(self):
        stock = Stock.objects.create(company=self.co, product=self.p, quantity=4, min_quantity=2)
        data = {'product':self.p.pk,'movement_type':'out','quantity':5,'min_quantity':2,'reason':'Livraison'}
        response = self.client.post(reverse('stock_update')+'?etat=seuil',data)
        self.assertEqual(response.status_code, 200)
        self.assertIn('quantity', response.context['stock_form'].errors)
        self.assertEqual(response.context['stock_form']['reason'].value(),'Livraison')
        self.assertContains(response,'<details open',html=False)
        stock.refresh_from_db()
        self.assertEqual(stock.quantity,4)
        self.assertFalse(self.co.stock_movements.exists())

    def test_mouvement_sans_changer_le_seuil(self):
        stock = Stock.objects.create(company=self.co, product=self.p, quantity=4, min_quantity=2)
        data = {'product':self.p.pk,'movement_type':'out','quantity':2}
        self.client.post(reverse('stock_update'),data)
        stock.refresh_from_db()
        self.assertEqual((stock.quantity,stock.min_quantity),(2,2))
        self.assertEqual(self.co.stock_movements.get().quantity,-2)

    def test_budget_et_graphique_meme_periode(self):
        today=timezone.localdate()
        for delta,amount in [(-90,7),(-89,2),(0,20),(1,5)]:
            Expense.objects.create(company=self.co,date=today+timedelta(days=delta),amount=amount,category='Transport')
        response=self.client.get(reverse('finance'))
        self.assertEqual(response.context['k']['expenses'],20)
        self.client.get(reverse('dashboard'),{'jours':90})
        response=self.client.get(reverse('finance'))
        self.assertEqual(response.context['k']['expenses'],22)
        self.assertEqual(sum(row['total'] for row in response.context['expenses']),22)

    def test_recherche_reference_client_et_produit_cible(self):
        Product.objects.create(company=self.co,sku='Autre',name='Article sans rapport')
        for q,kind in [('REF-P77','Produit'),('CL-Y','Client')]:
            with self.subTest(q=q):
                hits=self.client.get(reverse('global_search'),{'q':q}).json()['results']
                target=next((h for h in hits if h['type']==kind),None)
                self.assertIsNotNone(target)
                detail=self.client.get(target['url'])
                self.assertContains(detail,self.p.name if kind=='Produit' else self.c.name)
                self.assertNotContains(detail,'Article sans rapport')

    def test_clients_apres_premiere_page_et_sans_achat(self):
        for i in range(85):
            Customer.objects.create(company=self.co,code=f'P{i}',name=f'Acheteur {i:03}')
        response=self.client.get(reverse('customers'),{'page':2})
        self.assertIn('page',response.context)
        self.assertEqual(response.context['page'].paginator.count,86)
        self.assertNotContains(response,'9999 j')
        self.assertContains(response,'Aucun achat')

    def test_import_quantite_decimale_non_tronquee(self):
        day=timezone.localdate().isoformat()
        def line(ref,qty):
            return dict(reference=ref,date=day,customer_code=self.c.code,product_sku=self.p.sku,quantity=qty,unit_price='500')
        data=SimpleUploadedFile('ventes.json',json.dumps([line('V1',2.5),line('V2',2)]).encode())
        job=run_import(self.co,self.user,'sales',data)
        self.assertEqual(job.rows_valid,1)
        self.assertFalse(self.co.sales.filter(reference='V1').exists())
        self.assertIn('entier',job.details['errors'][0].lower())

    def test_import_ligne_manquante_comptee_une_fois(self):
        raw='code;name\nC1;Awa\nC2;\n'.encode()
        job=run_import(self.co,self.user,'customers',SimpleUploadedFile('clients.csv',raw))
        self.assertEqual((job.rows_valid,job.missing_values,job.quality_score),(1,1,50))

    def test_prix_francais_et_premier_doublon_invalide(self):
        data='sku;name;sale_price;cost_price\nF;Farine;-5;100\nF;Farine;1 250,50;400\n'.encode()
        job=run_import(self.co,self.user,'products',SimpleUploadedFile('prix.csv',data))
        self.assertEqual((job.rows_valid,job.duplicates),(1,0))
        self.assertEqual(self.co.products.get(sku='F').sale_price,Decimal('1250.50'))

    def test_apercu_colonnes_francaises_et_json_heterogene(self):
        from .importing import preview
        rows = [
            {'Code client':'C1', 'Nom':'Adama'},
            {'Nom':'Awa', 'Ville':'Dakar', 'Code client':'C2'},
        ]
        data = SimpleUploadedFile('clients.json', json.dumps(rows).encode())
        check = preview(data, 'customers')
        self.assertEqual([check['mapping'][field] for field in ('code','name','city')], ['Code client','Nom','Ville'])
        self.assertEqual(check['headers'], ['Code client', 'Nom', 'Ville'])
        self.assertEqual(check['table_rows'], [['C1', 'Adama', ''], ['C2','Awa','Dakar']])

    def test_recherche_indicateur_a_la_carte_et_prix_decimal(self):
        for query in ('chiffre d’affaires', "chiffre d'affaires", 'CA'):
            results = self.client.get(reverse('global_search'), {'q':query}).json()['results']
            hit = next(row for row in results if row['type'] == 'Indicateur')
            url, anchor = hit['url'].split('#')
            self.assertContains(self.client.get(url), f'id="{anchor}"')
        self.p.sale_price = Decimal('1250.50')
        self.p.save()
        self.assertContains(self.client.get(reverse('products')), '1.250,50 F CFA')

    def test_premier_inventaire_seuil_de_l_entreprise_et_zero_explicite(self):
        self.co.stock_alert_threshold = 12
        self.co.save()
        form = self.client.get(reverse('product_create')).context['form']
        self.assertEqual(form['min_quantity'].value(), 12)
        data = {'product':self.p.pk, 'movement_type':'adjustment', 'quantity':5}
        self.client.post(reverse('stock_update'), data)
        self.assertEqual(self.co.stocks.get().min_quantity, 12)
        self.client.post(reverse('stock_update'), {**data, 'min_quantity':0})
        self.assertEqual(self.co.stocks.get().min_quantity, 0)

    def test_rendu_des_charts_reserve_aux_ecrans_concernes(self):
        self.assertNotContains(self.client.get(reverse('stocks')), 'vendor/plotly.min.js')
        self.assertContains(self.client.get(reverse('dashboard')), 'vendor/plotly.min.js')
        self.client.logout()
        self.assertNotContains(self.client.get(reverse('login')), 'vendor/plotly.min.js')


    def test_import_partiel_conserve_les_champs_facultatifs(self):
        self.c.city, self.c.email = 'Dakar', 'client@example.org'
        self.c.save()
        content = f'code;name;city\n{self.c.code};Nom actualisé;\n'.encode()
        run_import(self.co, self.user, 'customers', SimpleUploadedFile('clients.csv', content))
        self.c.refresh_from_db()
        self.assertEqual((self.c.name, self.c.city, self.c.email), ('Nom actualisé','Dakar','client@example.org'))
        category = Category.objects.create(company=self.co, name='Céréales')
        self.p.category = category
        self.p.save()
        raw = f'sku;name;sale_price;cost_price\n{self.p.sku};Riz;500;250\n'.encode()
        run_import(self.co, self.user, 'products', SimpleUploadedFile('produits.csv', raw))
        self.p.refresh_from_db()
        self.assertEqual(self.p.category_id, category.pk)
