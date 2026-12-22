from datetime import date

from django.contrib.auth.models import User
from django.core.management import get_commands
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from apps.core.importing import run_import
from apps.core.models import Company, Membership, Expense, Stock
from services.analytics.assistant_engine import answer_question


class DonneesEntrepriseTests(TestCase):
    def setUp(self):
        self.co = Company.objects.create(name='Commerce test')
        self.user = User.objects.create_user('gerant')
        Membership.objects.create(user=self.user, company=self.co, role='admin')
        for dataset, data in [
            ('products','sku;name;sale_price;cost_price\nR;Riz;350;200\nH;Huile;1000;700'),
            ('customers','code;name\nC1;Client A\nC2;Client B'),
            ('sales','reference;date;customer_code;product_sku;quantity;unit_price;unit_cost\n'
             'V1;2026-10-22;C1;R;10;350;200\nV2;2026-10-23;C2;H;2;1000;700\nV3;2026-11-19;C2;H;1;1000;700')]:
            uploaded = SimpleUploadedFile('test.csv', data.encode())
            job = run_import(self.co, self.user, dataset, uploaded)
            self.assertEqual(job.status, 'completed')
        self.today = date(2026, 11, 20)

    def ask(self, q):
        return answer_question(self.co, q, self.today)

    def test_ca_mois_precedent_et_dates(self):
        for q in ['CA le mois dernier', 'CA du 01/10/2026 au 31/10/2026', 'CA en octobre 2026']:
            result = self.ask(q)
            self.assertIn('5.500 F CFA', result['answer'])
            self.assertIn('01/10/2026 au 31/10/2026', result['source'])
        self.assertIn('1.000 F CFA', self.ask('Mes ventes hier ?')['answer'])
        self.assertIn('préciser', self.ask('CA du 31/02/2026 au 02/03/2026')['source'])

    def test_classements_et_reference(self):
        self.assertIn('Client A — 3.500', self.ask('Mon meilleur client le mois dernier')['answer'])
        self.assertIn('Riz — 10 unités', self.ask('Top 1 des produits vendus en octobre 2026')['answer'])
        self.assertIn('2 unités vendues, soit 2.000 F CFA', self.ask('Ventes du produit H en octobre 2026')['answer'])
        self.assertIn('Riz — 1.500 F CFA', self.ask('Mes produits les plus rentables en octobre 2026')['answer'])
        Stock.objects.create(company=self.co, product=self.co.products.get(sku='R'), quantity=18, min_quantity=3)
        self.assertIn('18 unités', self.ask('Stock de riz ?')['answer'])
        self.assertIn('introuvable', self.ask('Stock de mangue ?')['answer'])

    def test_depenses_absence_de_ventes_et_perimetre(self):
        Expense.objects.create(company=self.co, date=self.today, category='Transport', amount=3500)
        result = self.ask('Quelles dépenses aujourd’hui ?')
        self.assertIn('Transport (3.500 F CFA)', result['answer'])
        self.assertIn('Registre des dépenses', result['source'])
        self.assertIn('journal couvre', self.ask('Mon CA en janvier 2026')['answer'])
        self.co.is_demo = True
        demo=self.ask('CA en octobre 2026')
        self.assertIn('Données de démonstration',demo['source'])
        self.assertIn('5.500 F CFA',demo['answer'])



class InstallationNeutreTests(TestCase):
    def test_connexion_vierge_sans_creation_automatique(self):
        self.assertEqual(self.client.get('/connexion/').status_code,200)
        self.client.get('/inscription/')
        self.assertFalse(User.objects.exists())
        self.assertFalse(Company.objects.exists())
        self.assertFalse(Membership.objects.exists())
        self.assertNotIn('preparer_acces',get_commands())
        self.assertNotIn('seed_demo',get_commands())

    def test_compte_utilisateur_reste_independant(self):
        autre = Company.objects.create(name='Organisation témoin')
        user=User.objects.create_user('profil-test',password='Essai-Prive!845a')
        self.assertTrue(self.client.login(username=user.username,password='Essai-Prive!845a'))
        self.client.get('/dashboard/')
        user.refresh_from_db()
        self.assertEqual(user.username,'profil-test')
        self.assertFalse(user.memberships.exists())
        self.assertEqual(list(Company.objects.all()),[autre])

    def test_acces_limite_a_son_espace(self):
        user=User.objects.create_user('compte-test')
        co=Company.objects.create(name='Organisation choisie')
        Company.objects.create(name='Autre organisation')
        Membership.objects.create(user=user,company=co,role='admin')
        self.client.force_login(user)
        response=self.client.post('/api/assistant/reponse/',{'question':'Mon CA ce mois-ci ?'})
        self.assertEqual(response.status_code,200)
        self.assertTrue(response.json()['source'].startswith(co.name))
        self.assertIn('Aucune vente terminée',response.json()['answer'])
        self.assertEqual(user.memberships.count(),1)
