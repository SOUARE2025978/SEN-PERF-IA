from datetime import date

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Company, Customer, Expense, Membership, Product, Sale, SaleLine, Stock


class SuppressionDonneesTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('gerant', password='MotDePasse-Solide-42')
        self.co = Company.objects.create(name='Boutique test')
        Membership.objects.create(user=self.user, company=self.co, role='admin')
        autre = Company.objects.create(name='Autre boutique')
        Expense.objects.create(company=autre, date=date(2026, 1, 5), category='Loyer', label='Loyer', amount=1000)
        self.p = Product.objects.create(company=self.co, sku='P1', name='Mil', sale_price=500, cost_price=300)
        Stock.objects.create(company=self.co, product=self.p, quantity=10)
        self.c = Customer.objects.create(company=self.co, code='C1', name='Awa')
        sale = Sale.objects.create(company=self.co, customer=self.c, reference='V1', date=date(2026, 1, 10), total=1000, cost_total=600)
        SaleLine.objects.create(sale=sale, product=self.p, quantity=2, unit_price=500, unit_cost=300)
        Expense.objects.create(company=self.co, date=date(2026, 1, 8), category='Transport', label='Camion', amount=2500)
        self.client.force_login(self.user)

    def test_page_affiche_les_compteurs(self):
        r = self.client.get(reverse('imports'))
        self.assertContains(r, 'Vos données enregistrées')
        self.assertContains(r, reverse('supprimer_donnees', args=['sales']))

    def test_confirmation_obligatoire(self):
        self.client.post(reverse('supprimer_donnees', args=['sales']))
        self.assertEqual(Sale.objects.filter(company=self.co).count(), 1)

    def test_suppression_des_ventes_et_depenses_limitee_a_l_entreprise(self):
        self.client.post(reverse('supprimer_donnees', args=['sales']), {'confirmer': '1'})
        self.client.post(reverse('supprimer_donnees', args=['expenses']), {'confirmer': '1'})
        self.assertEqual(Sale.objects.filter(company=self.co).count(), 0)
        self.assertEqual(Expense.objects.filter(company=self.co).count(), 0)
        self.assertEqual(Expense.objects.exclude(company=self.co).count(), 1)

    def test_produits_proteges_tant_que_des_ventes_existent(self):
        r = self.client.post(reverse('supprimer_donnees', args=['products']), {'confirmer': '1'}, follow=True)
        self.assertEqual(Product.objects.filter(company=self.co).count(), 1)
        self.assertContains(r, 'Supprimez d’abord les ventes')
        self.client.post(reverse('supprimer_donnees', args=['sales']), {'confirmer': '1'})
        self.client.post(reverse('supprimer_donnees', args=['products']), {'confirmer': '1'})
        self.assertEqual(Product.objects.filter(company=self.co).count(), 0)

    def test_clients_supprimes_ventes_conservees(self):
        self.client.post(reverse('supprimer_donnees', args=['customers']), {'confirmer': '1'})
        self.assertEqual(Customer.objects.filter(company=self.co).count(), 0)
        self.assertEqual(Sale.objects.filter(company=self.co, customer__isnull=True).count(), 1)

    def test_get_refuse_et_type_inconnu(self):
        self.assertEqual(self.client.get(reverse('supprimer_donnees', args=['sales'])).status_code, 405)
        self.client.post(reverse('supprimer_donnees', args=['nimportequoi']), {'confirmer': '1'})
        self.assertEqual(Sale.objects.filter(company=self.co).count(), 1)
